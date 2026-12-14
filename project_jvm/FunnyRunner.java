import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.util.Arrays;

public final class FunnyRunner {
    public static void main(String[] argv) throws Exception {
        if (argv.length < 2) {
            throw new IllegalArgumentException("Usage: FunnyRunner ClassName function [args...]");
        }
        Class<?> owner = Class.forName(argv[0]);
        Method method = null;
        for (Method candidate : owner.getDeclaredMethods()) {
            if (candidate.getName().equals(argv[1]) && candidate.getParameterCount() == argv.length - 2) {
                method = candidate;
                break;
            }
        }
        if (method == null) {
            throw new NoSuchMethodException(argv[1]);
        }
        Object[] values = new Object[argv.length - 2];
        Class<?>[] types = method.getParameterTypes();
        for (int i = 0; i < values.length; i++) {
            String arg = argv[i + 2].trim();
            if (types[i] == int.class) {
                values[i] = Integer.parseInt(arg);
            } else if (types[i] == ImmutableIntArray.class) {
                String inner = arg.substring(1, arg.length() - 1).trim();
                if (inner.isEmpty()) {
                    values[i] = ImmutableIntArray.of();
                } else {
                    String[] parts = inner.split(",");
                    int[] numbers = new int[parts.length];
                    for (int j = 0; j < parts.length; j++) {
                        numbers[j] = Integer.parseInt(parts[j].trim());
                    }
                    values[i] = ImmutableIntArray.of(numbers);
                }
            } else {
                throw new IllegalArgumentException("Unsupported argument type " + types[i]);
            }
        }
        try {
            Object result = method.invoke(null, values);
            if (result instanceof ImmutableIntArray) {
                ImmutableIntArray array = (ImmutableIntArray) result;
                int[] numbers = new int[array.length()];
                for (int i = 0; i < numbers.length; i++) {
                    numbers[i] = array.get(i);
                }
                System.out.println(Arrays.toString(numbers));
            } else if (result instanceof int[]) {
                System.out.println(Arrays.toString((int[]) result));
            } else {
                System.out.println(result);
            }
        } catch (InvocationTargetException exc) {
            Throwable cause = exc.getCause();
            cause.printStackTrace(System.err);
            System.exit(1);
        }
    }
}
