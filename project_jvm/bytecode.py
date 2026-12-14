import struct


class CompileError(Exception):
    pass


def u1(value):
    return struct.pack('>B', value)


def u2(value):
    return struct.pack('>H', value)


def u4(value):
    return struct.pack('>I', value)


class Pool:
    def __init__(self):
        self.items = []
        self.indices = {}

    def add(self, key, data):
        if key not in self.indices:
            self.items.append(data)
            self.indices[key] = len(self.items)
        return self.indices[key]

    def utf8(self, text):
        data = text.encode('utf-8')
        return self.add(('utf8', text), b'\x01' + u2(len(data)) + data)

    def cls(self, name):
        return self.add(('class', name), b'\x07' + u2(self.utf8(name)))

    def nat(self, name, desc):
        return self.add(('nat', name, desc), b'\x0c' + u2(self.utf8(name)) + u2(self.utf8(desc)))

    def method(self, owner, name, desc):
        return self.add(('method', owner, name, desc), b'\x0a' + u2(self.cls(owner)) + u2(self.nat(name, desc)))

    def integer(self, value):
        if not -(2 ** 31) <= value < 2 ** 31:
            raise CompileError(f'integer literal outside JVM int range: {value}')
        return self.add(('integer', value), b'\x03' + struct.pack('>i', value))

    def string(self, value):
        return self.add(('string', value), b'\x08' + u2(self.utf8(value)))

    def bytes(self):
        return u2(len(self.items) + 1) + b''.join(self.items)


class Code:
    def __init__(self, pool):
        self.pool = pool
        self.data = bytearray()
        self.labels = {}
        self.jumps = []
        self.counter = 0

    def emit(self, opcode, *args):
        self.data.extend(u1(opcode))
        for arg in args:
            self.data.extend(u1(arg))

    def wide(self, opcode, index):
        if index < 256:
            self.data.extend(bytes([opcode, index]))
        else:
            self.data.extend(bytes([0xc4, opcode]) + u2(index))

    def load(self, index, kind):
        self.wide(0x19 if kind == 'int[]' else 0x15, index)

    def store(self, index, kind):
        self.wide(0x3a if kind == 'int[]' else 0x36, index)

    def number(self, value):
        if value == -1:
            self.emit(0x02)
        elif 0 <= value <= 5:
            self.emit(0x03 + value)
        elif -128 <= value <= 127:
            self.data.extend(b'\x10' + struct.pack('>b', value))
        elif -32768 <= value <= 32767:
            self.data.extend(b'\x11' + struct.pack('>h', value))
        else:
            idx = self.pool.integer(value)
            self.data.extend(bytes([0x12, idx]) if idx <= 255 else b'\x13' + u2(idx))

    def mark(self, label):
        if label in self.labels:
            raise CompileError(f'duplicate label {label}')
        self.labels[label] = len(self.data)

    def fresh(self):
        self.counter += 1
        return f'@{self.counter}'

    def jump(self, opcode, label):
        pos = len(self.data)
        self.data.extend(bytes([opcode, 0, 0]))
        self.jumps.append((pos, label))

    def invoke(self, opcode, owner, name, desc):
        self.data.extend(u1(opcode) + u2(self.pool.method(owner, name, desc)))

    def finish(self):
        for pos, label in self.jumps:
            if label not in self.labels:
                raise CompileError(f'unknown label: {label}')
            offset = self.labels[label] - pos
            if not -32768 <= offset <= 32767:
                raise CompileError('jump exceeds 16-bit bytecode offset')
            self.data[pos + 1:pos + 3] = struct.pack('>h', offset)
        if len(self.data) > 65535:
            raise CompileError('method is too large')
        return bytes(self.data)


KINDS = {'int': 'I', 'bool': 'Z', 'int[]': 'LImmutableIntArray;'}


def method_desc(params, returns):
    args = ''.join(KINDS[item['type']] for item in params)
    if len(returns) == 1:
        value = KINDS[returns[0]['type']]
    else:
        if not all(item['type'] == 'int' for item in returns):
            raise CompileError('multiple returns must all be int for int[] ABI')
        value = '[I'
    return f'({args}){value}'


class Compiler:
    CMP = {'==': 0x9f, '!=': 0xa0, '<': 0xa1, '>=': 0xa2, '>': 0xa3, '<=': 0xa4}
    ARITH = {'+': 0x60, '-': 0x64, '*': 0x68, '/': 0x6c}

    def __init__(self, name, functions):
        if not name.isidentifier() or not name.isascii():
            raise CompileError(f'invalid class name: {name}')
        self.name = name
        self.functions = functions
        self.pool = Pool()

    def function(self, name, function, locals_):
        code = Code(self.pool)
        params = function['params']
        returns = function['returns']
        instructions = function['instructions']
        types = {x['name']: x['type'] for x in params + returns}
        types.update(locals_)
        for inst in instructions:
            if 'dst' in inst:
                types[inst['dst']] = inst['type']
            if inst['op'] == 'call':
                for dst, kind in zip(inst['dsts'], inst['types']):
                    types[dst] = kind
        order = [x['name'] for x in params]
        order += [x for x in types if x not in order]
        slots = {name: i for i, name in enumerate(order)}
        scratch = len(slots)

        def read(value):
            if value not in slots:
                raise CompileError(f'undefined IR value: {value}')
            code.load(slots[value], types[value])

        def write(value):
            code.store(slots[value], types[value])

        for value in order[len(params):]:
            if types[value] == 'int[]':
                code.number(0)
                code.emit(0xbc, 10)
                code.invoke(0xb8, 'ImmutableIntArray', 'of', '([I)LImmutableIntArray;')
            else:
                code.number(0)
            write(value)

        for inst in instructions:
            op = inst['op']
            if op == 'label':
                code.mark(inst['name'])
            elif op == 'const':
                code.number(int(inst['value']))
                write(inst['dst'])
            elif op == 'copy':
                read(inst['src'])
                write(inst['dst'])
            elif op == 'un':
                read(inst['arg'])
                if inst['operator'] == '-':
                    code.emit(0x74)
                elif inst['operator'] == 'not':
                    code.number(1)
                    code.emit(0x82)
                else:
                    raise CompileError(f'unknown unary operator {inst["operator"]}')
                write(inst['dst'])
            elif op == 'bin':
                read(inst['left'])
                read(inst['right'])
                operator = inst['operator']
                if operator in self.ARITH:
                    code.emit(self.ARITH[operator])
                elif operator in self.CMP:
                    if types[inst['left']] == 'int[]':
                        code.invoke(0xb8, self.name, '$arrayEquals',
                                    '(LImmutableIntArray;LImmutableIntArray;)Z')
                        if operator == '!=':
                            code.number(1)
                            code.emit(0x82)
                    else:
                        yes, end = code.fresh(), code.fresh()
                        code.jump(self.CMP[operator], yes)
                        code.number(0)
                        code.jump(0xa7, end)
                        code.mark(yes)
                        code.number(1)
                        code.mark(end)
                else:
                    raise CompileError(f'unsupported binary operator {operator}')
                write(inst['dst'])
            elif op == 'get':
                read(inst['array'])
                read(inst['index'])
                code.invoke(0xb6, 'ImmutableIntArray', 'get', '(I)I')
                write(inst['dst'])
            elif op == 'set':
                read(inst['array'])
                read(inst['index'])
                read(inst['value'])
                code.invoke(0xb6, 'ImmutableIntArray', 'with', '(II)LImmutableIntArray;')
                write(inst['dst'])
            elif op == 'call':
                target = inst['name']
                for arg in inst['args']:
                    read(arg)
                if target == 'length':
                    if len(inst['args']) != 1:
                        raise CompileError('length expects one argument')
                    code.invoke(0xb6, 'ImmutableIntArray', 'length', '()I')
                else:
                    if target not in self.functions:
                        raise CompileError(f'unknown IR function {target}')
                    code.invoke(0xb8, self.name, target,
                                method_desc(self.functions[target]['params'], self.functions[target]['returns']))
                if len(inst['dsts']) == 1:
                    write(inst['dsts'][0])
                else:
                    code.store(scratch, 'int[]')
                    for index, dst in enumerate(inst['dsts']):
                        code.load(scratch, 'int[]')
                        code.number(index)
                        code.emit(0x2e)
                        write(dst)
            elif op == 'branch':
                read(inst['cond'])
                code.jump(0x9a, inst['true'])
                code.jump(0xa7, inst['false'])
            elif op == 'jump':
                code.jump(0xa7, inst['target'])
            elif op in ('assert', 'assume'):
                read(inst['cond'])
                ok = code.fresh()
                code.jump(0x9a, ok)
                code.data.extend(b'\xbb' + u2(self.pool.cls('java/lang/AssertionError')))
                code.emit(0x59)
                text = f'{op} failed in {name}'
                idx = self.pool.string(text)
                code.data.extend(bytes([0x12, idx]) if idx <= 255 else b'\x13' + u2(idx))
                code.invoke(0xb7, 'java/lang/AssertionError', '<init>', '(Ljava/lang/Object;)V')
                code.emit(0xbf)
                code.mark(ok)
            elif op == 'ret':
                values = inst['values']
                if len(values) == 1:
                    read(values[0])
                    code.emit(0xb0 if returns[0]['type'] == 'int[]' else 0xac)
                else:
                    code.number(len(values))
                    code.emit(0xbc, 10)
                    for index, value in enumerate(values):
                        code.emit(0x59)
                        code.number(index)
                        read(value)
                        code.emit(0x4f)
                    code.emit(0xb0)
            else:
                raise CompileError(f'unsupported IR instruction {op}')
        return code.finish(), max(len(slots) + 1, 1)

    def array_equals(self):
        code = Code(self.pool)
        start, yes, no = code.fresh(), code.fresh(), code.fresh()
        code.load(0, 'int[]')
        code.load(1, 'int[]')
        code.jump(0xa5, yes)
        code.load(0, 'int[]')
        code.invoke(0xb6, 'ImmutableIntArray', 'length', '()I')
        code.load(1, 'int[]')
        code.invoke(0xb6, 'ImmutableIntArray', 'length', '()I')
        code.jump(0xa0, no)
        code.number(0)
        code.store(2, 'int')
        code.mark(start)
        code.load(2, 'int')
        code.load(0, 'int[]')
        code.invoke(0xb6, 'ImmutableIntArray', 'length', '()I')
        code.jump(0xa2, yes)
        code.load(0, 'int[]')
        code.load(2, 'int')
        code.invoke(0xb6, 'ImmutableIntArray', 'get', '(I)I')
        code.load(1, 'int[]')
        code.load(2, 'int')
        code.invoke(0xb6, 'ImmutableIntArray', 'get', '(I)I')
        code.jump(0xa0, no)
        code.emit(0x84, 2, 1)
        code.jump(0xa7, start)
        code.mark(yes)
        code.number(1)
        code.emit(0xac)
        code.mark(no)
        code.number(0)
        code.emit(0xac)
        return code.finish()

    def build(self, locals_by_name):
        methods = []
        self.pool.cls(self.name)
        self.pool.cls('java/lang/Object')
        code_attr = self.pool.utf8('Code')
        for name, function in self.functions.items():
            desc = method_desc(function['params'], function['returns'])
            method_name = self.pool.utf8(name)
            method_type = self.pool.utf8(desc)
            body, max_locals = self.function(name, function, locals_by_name.get(name, {}))
            content = u2(64) + u2(max_locals) + u4(len(body)) + body + u2(0) + u2(0)
            attributes = u2(code_attr) + u4(len(content)) + content
            methods.append(u2(0x0009) + u2(method_name) + u2(method_type) + u2(1) + attributes)
        if any(inst['op'] == 'bin' and inst['operator'] in ('==', '!=')
               for function in self.functions.values() for inst in function['instructions']):
            name_index = self.pool.utf8('$arrayEquals')
            desc_index = self.pool.utf8('(LImmutableIntArray;LImmutableIntArray;)Z')
            body = self.array_equals()
            content = u2(8) + u2(3) + u4(len(body)) + body + u2(0) + u2(0)
            attr = u2(code_attr) + u4(len(content)) + content
            methods.append(u2(0x000a) + u2(name_index) + u2(desc_index) + u2(1) + attr)
        return (b'\xca\xfe\xba\xbe' + u2(0) + u2(49) + self.pool.bytes()
                + u2(0x0031) + u2(self.pool.cls(self.name))
                + u2(self.pool.cls('java/lang/Object')) + u2(0) + u2(0)
                + u2(len(methods)) + b''.join(methods) + u2(0))
