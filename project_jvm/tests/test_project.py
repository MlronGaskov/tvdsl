import json
import os
import shutil
import sys
import subprocess
import tempfile
import unittest
from pathlib import Path

from project_jvm.bytecode import CompileError
from project_jvm.main import compile_file

ROOT = Path(__file__).resolve().parents[1]


class CompilationTests(unittest.TestCase):
    def compile(self, text, **options):
        return compile_file(text, **options)

    def test_user_examples(self):
        for name in ('reverse', 'sqrt'):
            with self.subTest(name=name):
                source = (ROOT / 'tests' / 'fixtures' / f'{name}.funny').read_text()
                data, functions = self.compile(source)
                self.assertEqual(data[:4], b'\xca\xfe\xba\xbe')
                self.assertIn('main', functions)

    def test_array_growth_and_local_type_inference(self):
        source = 'main() returns r:int[] uses a { a[0] = 42; r = a; }'
        data, _ = self.compile(source)
        self.assertGreater(len(data), 100)

    def test_parameter_write_rejected(self):
        source = 'main(a:int[]) returns r:int { a[0] = 7; r = 1; }'
        with self.assertRaisesRegex(CompileError, 'cannot assign to parameter'):
            self.compile(source)

    def test_scalar_parameter_write_rejected(self):
        source = 'main(a:int) returns r:int { a = 7; r = a; }'
        with self.assertRaisesRegex(CompileError, 'cannot assign to parameter'):
            self.compile(source)

    def test_type_error(self):
        source = 'main(a:int[]) returns r:int { r = a; }'
        with self.assertRaisesRegex(CompileError, 'cannot assign'):
            self.compile(source)

    def test_unknown_variable(self):
        with self.assertRaisesRegex(CompileError, 'unknown variable'):
            self.compile('main() returns r:int { r = missing; }')

    def test_invalid_args(self):
        source = 'f(a:int) returns r:int { r = a; } main() returns r:int { r = f(1, 2); }'
        with self.assertRaisesRegex(CompileError, 'expects 1 arguments'):
            self.compile(source)

    def test_quantifiers_are_not_runtime_executable(self):
        source = (ROOT / 'tests' / 'fixtures' / 'reverse.funny').read_text()
        with self.assertRaisesRegex(CompileError, 'forall/exists'):
            self.compile(source, runtime_asserts=True)


    def test_stage_snapshots(self):
        stages = {}
        source = 'main(a:int) returns r:int uses x { x = a + 1; r = x * 1 + 0; }'
        self.compile(source, enable_opt=True, stages=stages)
        self.assertEqual(set(stages), {
            '01_tokens', '02_ast', '03_typed_ast',
            '04_ir_before', '04_ir_after', '04_flow'
        })
        self.assertEqual(stages['01_tokens'][-1]['kind'], 'EOF')
        self.assertNotIn('inferred_type', str(stages['02_ast']))
        self.assertIn('inferred_type', str(stages['03_typed_ast']))
        self.assertGreater(len(stages['04_ir_before']['main']['instructions']),
                           len(stages['04_ir_after']['main']['instructions']))
        self.assertIn('cfg', stages['04_flow']['main'])

    @unittest.skipUnless(shutil.which('javap'), 'javap not installed')
    def test_dump_flags(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            proc = subprocess.run([
                sys.executable, '-m', 'project_jvm.main',
                str(ROOT / 'examples' / 'asserts.funny'),
                '--class-name', 'DumpExample', '--out', str(output),
                '--dump-stages', '--dump-bytecode', '--opt'
            ], cwd=ROOT.parent, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue((output / 'DumpExample.class').is_file())
            dump = output / 'dumps' / 'DumpExample'
            with (dump / '01_tokens.json').open(encoding='utf-8') as stream:
                tokens = json.load(stream)
            self.assertEqual(tokens[-1]['kind'], 'EOF')
            with (dump / '04_flow.json').open(encoding='utf-8') as stream:
                flow = json.load(stream)
            self.assertIn('main', flow)
            text = (dump / 'bytecode.txt').read_text(encoding='utf-8')
            self.assertIn('iadd', text)
            self.assertIn('ireturn', text)


class RuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runtime = Path(os.environ.get('FUNNY_RUNTIME_JAR', ROOT / 'runtime' / 'funny-runtime.jar'))
        if not cls.runtime.is_file():
            raise unittest.SkipTest('Download project/runtime/funny-runtime.jar to project_jvm/runtime/')
        cls.folder = tempfile.TemporaryDirectory()
        cls.root = Path(cls.folder.name)
        cls.cp = os.pathsep.join((str(cls.root), str(cls.runtime.resolve())))
        subprocess.run(['javac', '-cp', cls.cp, '-d', str(cls.root), str(ROOT / 'FunnyRunner.java')],
                       check=True, capture_output=True)
        cls.serial = 0

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, 'folder'):
            cls.folder.cleanup()

    def invoke(self, source, args=(), method='main', checks=False, optimized=False):
        RuntimeTests.serial += 1
        name = f'TestCase{RuntimeTests.serial}'
        data, _ = compile_file(source, name, checks, optimized)
        (self.root / f'{name}.class').write_bytes(data)
        return subprocess.run(['java', '-cp', self.cp, 'FunnyRunner', name, method, *map(str, args)],
                              capture_output=True, text=True)

    def test_reverse(self):
        src = (ROOT / 'tests' / 'fixtures' / 'reverse.funny').read_text()
        for args, expected in [(("[1,2,3,4]", 4), '[4, 3, 2, 1]'),
                               (("[4,1,9]", 3), '[9, 1, 4]'),
                               (("[7]", 1), '[7]')]:
            with self.subTest(args=args):
                for opt in (False, True):
                    run = self.invoke(src, args, optimized=opt)
                    self.assertEqual(run.returncode, 0, run.stderr)
                    self.assertEqual(run.stdout.strip(), expected)

    def test_sqrt(self):
        src = (ROOT / 'tests' / 'fixtures' / 'sqrt.funny').read_text()
        for n, expected in [(0, 0), (1, 1), (2, 1), (8, 2), (9, 3), (17, 4), (32, 5), (100, 10)]:
            with self.subTest(n=n):
                for opt in (False, True):
                    run = self.invoke(src, (n,), optimized=opt)
                    self.assertEqual(run.returncode, 0, run.stderr)
                    self.assertEqual(run.stdout.strip(), str(expected))

    def test_sqrt_runtime_contract(self):
        src = (ROOT / 'tests' / 'fixtures' / 'sqrt.funny').read_text()
        run = self.invoke(src, (17,), checks=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.strip(), '4')

    def test_growarray(self):
        src = (ROOT / 'examples' / 'growarray.funny').read_text()
        run = self.invoke(src, method='growarray')
        self.assertEqual(run.stdout.strip(), '[42, 0, 0, 17]')

    def test_copy_on_write(self):
        src = 'main(a:int[]) returns r:int[] uses b:int[] { b = a; b[0] = 9; r = a; }'
        run = self.invoke(src, ('[1,2]',))
        self.assertEqual(run.stdout.strip(), '[1, 2]')

    def test_inferred_array_growth(self):
        src = 'main() returns r:int[] uses a { a[2] = 5; r = a; }'
        run = self.invoke(src)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.strip(), '[0, 0, 5]')

    def test_length(self):
        src = 'main(a:int[]) returns r:int { r = length(a); }'
        self.assertEqual(self.invoke(src, ('[9,8,7]',)).stdout.strip(), '3')

    def test_disabled_assert_not_evaluated(self):
        src = 'main(a:int[]) returns r:int { assert a[10] == 5; r = length(a); }'
        off = self.invoke(src, ('[1]',))
        on = self.invoke(src, ('[1]',), checks=True)
        self.assertEqual(off.returncode, 0, off.stderr)
        self.assertEqual(off.stdout.strip(), '1')
        self.assertNotEqual(on.returncode, 0)
        self.assertIn('ArrayIndexOutOfBoundsException', on.stderr)

    def test_array_equality_by_value(self):
        src = 'main(a:int[], b:int[]) returns r:int { if (a == b) { r = 1; } else { r = 0; } }'
        self.assertEqual(self.invoke(src, ('[1,2]', '[1,2]')).stdout.strip(), '1')
        self.assertEqual(self.invoke(src, ('[1,2]', '[1,3]')).stdout.strip(), '0')

    def test_short_circuit(self):
        src = 'main(n:int) requires n == 0 or 10 / n > 1 returns r:int { r = n; }'
        run = self.invoke(src, (0,), checks=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.strip(), '0')

    def test_tuple(self):
        src = (ROOT / 'examples' / 'tuple.funny').read_text()
        self.assertEqual(self.invoke(src, (4,)).stdout.strip(), '13')
        self.assertEqual(self.invoke(src, (4,), method='pair').stdout.strip(), '[5, 8]')

    def test_recursion(self):
        src = (ROOT / 'examples' / 'recursion.funny').read_text()
        self.assertEqual(self.invoke(src, (6,)).stdout.strip(), '720')

    def test_division_by_zero(self):
        src = (ROOT / 'examples' / 'divzero.funny').read_text()
        run = self.invoke(src, (5,))
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('ArithmeticException', run.stderr)

    def test_array_index(self):
        src = 'main(a:int[]) returns r:int { r = a[4]; }'
        run = self.invoke(src, ('[1,2]',))
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('ArrayIndexOutOfBoundsException', run.stderr)

    def test_negative_array_write(self):
        src = 'main() returns r:int[] { r[-1] = 4; }'
        run = self.invoke(src)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('ArrayIndexOutOfBoundsException', run.stderr)

    def test_runtime_asserts_flag(self):
        src = (ROOT / 'examples' / 'asserts.funny').read_text()
        off = self.invoke(src, (9,))
        on = self.invoke(src, (9,), checks=True)
        self.assertEqual(off.stdout.strip(), '10')
        self.assertEqual(off.returncode, 0)
        self.assertNotEqual(on.returncode, 0)
        self.assertIn('AssertionError', on.stderr)
        good = self.invoke(src, (8,), checks=True)
        self.assertEqual(good.stdout.strip(), '9')
        self.assertEqual(good.returncode, 0)

    def test_requires_and_assume(self):
        src = (ROOT / 'examples' / 'asserts.funny').read_text()
        self.assertIn('AssertionError', self.invoke(src, (-1,), checks=True).stderr)
        self.assertIn('AssertionError', self.invoke(src, (10,), checks=True).stderr)


if __name__ == '__main__':
    unittest.main()
