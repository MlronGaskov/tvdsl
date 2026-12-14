# Funny → JVM

Компилятор переиспользует `hw02_parsing`, `hw03_types` и `hw04_ir`; `hw01_regex_dfa` используется лексером HW2.

## Требования

Python 3.10+, JDK 8+ (`java`, `javac`). Для запуска нужен официальный [`funny-runtime.jar`](https://github.com/nsu-fit/TVDSL/blob/main/project/runtime/funny-runtime.jar) в `project_jvm/runtime/funny-runtime.jar`.

В PowerShell из корня репозитория:

```powershell
New-Item -ItemType Directory -Force project_jvm/runtime | Out-Null
Invoke-WebRequest https://raw.githubusercontent.com/nsu-fit/TVDSL/main/project/runtime/funny-runtime.jar -OutFile project_jvm/runtime/funny-runtime.jar
```

## Компиляция и запуск

```powershell
python -m project_jvm.main project_jvm/tests/fixtures/reverse.funny --class-name Reverse --run --args "[1,2,3,4]" 4
python -m project_jvm.main project_jvm/tests/fixtures/sqrt.funny --class-name Sqrt --run --args 17
python -m project_jvm.main project_jvm/examples/growarray.funny --class-name Growarray --run --call growarray
```

`--out PATH` задаёт папку `.class` (по умолчанию `project_jvm/build`); `--opt` включает оптимизации HW4; `--run` вызывает метод через `FunnyRunner.java`; `--call NAME` задаёт имя метода; `--args` принимает целые числа и массивы в формате `[1,2,3]`; `--runtime-jar PATH` задаёт путь к JAR.

```powershell
python -m project_jvm.main project_jvm/examples/asserts.funny --class-name Asserts --run --args 9
python -m project_jvm.main project_jvm/examples/asserts.funny --class-name Asserts --run --runtime-asserts --args 9
```

Без флага возвращает `10`; с флагом бросает `AssertionError`. Проверки `requires`, `ensures`, `invariant`, `assert`, `assume` выполняются только с `--runtime-asserts`. Кванторы `forall`/`exists` в этом режиме не поддерживаются; без флага остаются статическими аннотациями.

## Выгрузка этапов компиляции

```powershell
python -m project_jvm.main project_jvm/tests/fixtures/sqrt.funny --class-name Sqrt --opt --dump-stages --dump-bytecode
python -m project_jvm.main project_jvm/tests/fixtures/sqrt.funny --class-name Sqrt --opt --dump-stages --dump-bytecode --run --args 17
```

`--dump-stages` сохраняет промежуточные представления в `project_jvm/build/dumps/Sqrt/`:

- `01_tokens.json` - токены по правилам HW1 (лексер HW2).
- `02_ast.json` - AST из HW2.
- `03_typed_ast.json` - AST с типами из HW3.
- `04_ir_before.json`, `04_ir_after.json` - IR HW4 до/после оптимизаций.
- `04_flow.json` - CFG, граф конфликтов, цвета, метрики HW4.

`--dump-bytecode` сохраняет `bytecode.txt` - дизассемблированный JVM-байткод (`javap -c -p -s`, требуется JDK). Флаги независимы; без `--opt` IR до и после одинаковый. Путь базовой папки задаётся через `--out`.

## Тесты

```powershell
python -m unittest discover -s project_jvm/tests -v
```

## JVM ABI

Один `public final` класс на модуль; методы Funny - `public static`. `int` → `I`, `int[]` → `LImmutableIntArray;`, несколько возвращаемых `int` → `[I`. Для массивов используются `of/get/with/length` из официального рантайма. Локальные и возвращаемые массивы инициализируются пустыми. Параметры нельзя изменять. Деление на ноль и неверные индексы проверяет JVM/рантайм. Класс-файлы создаются напрямую (версия 49, Java 5; запускаются на JDK 8+).

Подробности и демонстрация - в [REPORT.md](REPORT.md).
