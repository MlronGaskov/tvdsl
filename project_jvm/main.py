import argparse
import copy
import json
import os
import subprocess
import sys
from pathlib import Path

from hw02_parsing.lexer import LexicalError, tokenize
from hw02_parsing.parser import parse_source
from hw03_types.semantic import analyze
from hw04_ir.flow import cfg, interference, color, metrics
from hw04_ir.ir import generate
from hw04_ir.optimize import optimize
from project_jvm.bytecode import CompileError, Compiler


def walk_statements(statement):
    yield statement
    if statement['type'] == 'Block':
        for item in statement['statements']:
            yield from walk_statements(item)
    elif statement['type'] == 'If':
        yield from walk_statements(statement['then'])
        if statement['otherwise'] is not None:
            yield from walk_statements(statement['otherwise'])
    elif statement['type'] == 'While':
        yield from walk_statements(statement['body'])


def validate(ast):
    errors = []
    for func in ast['declarations']:
        if func['type'] != 'Function':
            continue
        params = {item['name'] for item in func['params']}
        locals_ = {item['name']: item for item in func['uses']}
        for stmt in walk_statements(func['body']):
            if stmt['type'] not in ('Assign', 'MultiAssign'):
                continue
            targets = [stmt['target']] if stmt['type'] == 'Assign' else stmt['targets']
            for target in targets:
                if target['name'] in params:
                    errors.append(f"{target['line']}:{target['column']}: cannot assign to parameter '{target['name']}'")
            if stmt['type'] == 'Assign' and stmt['value']['type'] == 'ArraySet':
                name = stmt['target']['name']
                if name in locals_ and locals_[name]['var_type'] is None:
                    locals_[name].setdefault('inferred_type', 'int[]')
    return errors


def without_checks(ast):
    result = copy.deepcopy(ast)
    result['declarations'] = [d for d in result['declarations'] if d['type'] == 'Function']
    for func in result['declarations']:
        func['requires'] = None
        func['ensures'] = None
        for stmt in walk_statements(func['body']):
            if stmt['type'] == 'While':
                stmt['invariant'] = None
            elif stmt['type'] in ('Assert', 'Assume'):
                stmt.clear()
                stmt.update(type='Block', statements=[])
    return result


def has_quantifier(value):
    if isinstance(value, dict):
        return value.get('type') == 'Quantifier' or any(has_quantifier(v) for v in value.values())
    if isinstance(value, list):
        return any(has_quantifier(v) for v in value)
    return False


def compile_file(source, classname='Main', runtime_asserts=False, enable_opt=False, stages=None):
    ast, errors = parse_source(source, with_positions=True)
    if errors:
        raise CompileError('\n'.join(errors))
    if stages is not None:
        stages['01_tokens'] = [vars(token) for token in tokenize(source)]
        stages['02_ast'] = copy.deepcopy(ast)
    errors = validate(ast)
    ast, semantic_errors = analyze(ast)
    errors.extend(semantic_errors)
    if errors:
        raise CompileError('\n'.join(errors))
    if stages is not None:
        stages['03_typed_ast'] = copy.deepcopy(ast)
    if runtime_asserts and has_quantifier(ast):
        raise CompileError('runtime evaluation of forall/exists is unsupported; compile without --runtime-asserts')
    prepared = ast if runtime_asserts else without_checks(ast)
    functions = generate(prepared)
    if stages is not None:
        stages['04_ir_before'] = copy.deepcopy(functions)
    if enable_opt:
        for function in functions.values():
            function['instructions'] = optimize(function['instructions'])
    if stages is not None:
        stages['04_ir_after'] = copy.deepcopy(functions)
        stages['04_flow'] = {}
        for name, function in functions.items():
            blocks = cfg(function['instructions'])
            graph = interference(blocks)
            colors = color(graph)
            stages['04_flow'][name] = {
                'cfg': blocks, 'interference': graph, 'colors': colors,
                'metrics': {'before': metrics(stages['04_ir_before'][name]['instructions']),
                            'after': metrics(function['instructions']),
                            'colors': len(set(colors.values()))}
            }
    locals_by_name = {}
    for func in prepared['declarations']:
        if func['type'] != 'Function':
            continue
        locals_by_name[func['name']] = {
            item['name']: item['var_type'] or item.get('inferred_type')
            for item in func['uses']
        }
    return Compiler(classname, functions).build(locals_by_name), functions


def main():
    parser = argparse.ArgumentParser(description='Funny to JVM bytecode compiler')
    parser.add_argument('source', type=Path)
    parser.add_argument('--out', type=Path, default=Path('project_jvm/build'))
    parser.add_argument('--class-name', default='Main')
    parser.add_argument('--opt', action='store_true')
    parser.add_argument('--dump-stages', action='store_true')
    parser.add_argument('--dump-bytecode', action='store_true')
    parser.add_argument('--runtime-asserts', action='store_true')
    parser.add_argument('--run', action='store_true')
    parser.add_argument('--call', default='main')
    parser.add_argument('--args', nargs='*', default=[])
    parser.add_argument('--runtime-jar', type=Path,
                        default=Path(os.environ.get('FUNNY_RUNTIME_JAR', 'project_jvm/runtime/funny-runtime.jar')))
    args = parser.parse_args()
    if not args.source.is_file():
        parser.error('source file not found')
    if args.source.suffix.lower() not in ('.funny', '.txt'):
        parser.error('expected .funny or .txt source')
    try:
        stages = {} if args.dump_stages else None
        data, functions = compile_file(args.source.read_text(encoding='utf-8-sig'),
                                       args.class_name, args.runtime_asserts, args.opt, stages)
        args.out.mkdir(parents=True, exist_ok=True)
        target = args.out / f'{args.class_name}.class'
        target.write_bytes(data)
        print(target, flush=True)
        if args.dump_stages or args.dump_bytecode:
            dumps = args.out / 'dumps' / args.class_name
            dumps.mkdir(parents=True, exist_ok=True)
            if args.dump_stages:
                for name, content in stages.items():
                    (dumps / f'{name}.json').write_text(
                        json.dumps(content, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            if args.dump_bytecode:
                listing = subprocess.run(
                    ['javap', '-classpath', str(args.out.resolve()), '-c', '-p', '-s', args.class_name],
                    check=True, capture_output=True, text=True)
                (dumps / 'bytecode.txt').write_text(listing.stdout, encoding='utf-8')
            print(dumps, flush=True)
        if args.run:
            if args.call not in functions:
                raise CompileError(f'unknown function: {args.call}')
            if not args.runtime_jar.is_file():
                raise CompileError(f'runtime jar not found: {args.runtime_jar}\nDownload it from https://github.com/nsu-fit/TVDSL/blob/main/project/runtime/funny-runtime.jar')
            runner = Path(__file__).with_name('FunnyRunner.java')
            cp = os.pathsep.join((str(args.out.resolve()), str(args.runtime_jar.resolve())))
            subprocess.run(['javac', '-cp', cp, '-d', str(args.out), str(runner)], check=True)
            subprocess.run(['java', '-cp', cp, 'FunnyRunner', args.class_name, args.call, *args.args], check=True)
    except (LexicalError, CompileError, ValueError, subprocess.CalledProcessError, OSError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == '__main__':
    main()
