import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicLong;

public class Work {
    public static void main(String[] args) {
        var sum = new AtomicLong();
        var words = new ConcurrentHashMap<Integer, String>();
        try (var pool = Executors.newFixedThreadPool(4)) {
            for (int thread = 0; thread < 4; thread++) {
                int me = thread;
                pool.submit(() -> {
                    for (int i = 0; i < 20000; i++) {
                        sum.addAndGet(i);
                        words.merge(i % 97, "x" + me, (old, more) -> old.length() > 50 ? more : old + more);
                    }
                });
            }
        }
        System.gc();
        System.out.println(sum + " " + words.hashCode() + " " + UUID.randomUUID() + " " + System.nanoTime()
                + " " + new Object().hashCode());
    }
}
