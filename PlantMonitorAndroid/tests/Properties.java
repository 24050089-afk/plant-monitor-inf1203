package vn.plantmonitor.app;

import java.util.Random;
import java.util.Set;

public final class Properties {
    private static void check(boolean ok) {
        if (!ok) throw new AssertionError();
    }

    public static void main(String[] args) {
        Random random = new Random(2312);
        for (int i = 0; i < 10000; i++) {
            int n = random.nextInt(600);
            String key = "x".repeat(n);
            check(Rules.validToken(key) == (n >= 32 && n <= 512));
            check(!Rules.validToken(key + "\r\n"));
            long session = random.nextLong();
            check(Rules.current(true, session, session));
            check(!Rules.current(false, session, session));
            check(!Rules.current(true, session, session - 1));
            String ip = "192.168.1." + n;
            try {
                String url = Rules.validateBaseUrl(ip);
                check(n < 256 && Rules.validateBaseUrl(url).equals(url));
            } catch (IllegalArgumentException e) { check(n > 255); }
        }
        for (String bad : new String[]{"8.8.8.8", "172.32.0.1", "http://10.0.0.1:8766",
                "http://10.1.1.1:8767/?x", "http://user@10.0.0.1:8767"}) {
            try { Rules.validateBaseUrl(bad); throw new AssertionError(bad); }
            catch (IllegalArgumentException expected) { }
        }
        for (int mask = 0; mask < 32; mask++) {
            String title = Rules.health((mask&1)>0, (mask&2)>0, (mask&4)>0, mask&8, mask&16);
            check(title.equals("Có vùng lá khỏe") == (mask == 19));
            check(title.equals("Có dấu hiệu bệnh") == ((mask&7) == 7));
        }
        check(Rules.stationLabel(7).contains("Mô hình 1"));
        check(Rules.stationLabel(18).contains("Mô hình 2"));
        check(Rules.stationLabel(10).contains("Chưa xác nhận"));
        check(Rules.deviceLabel("on").equals("ESP báo bật"));
        check(Rules.deviceLabel("off").equals("Đã tắt"));
        check(Rules.deviceLabel("offline").contains("chưa kết nối"));
        for (String state : new String[]{"starting","stopping","unsupported","fault","unknown",""}) {
            check(!Rules.deviceLabel(state).equals("Đã tắt"));
            check(!Rules.deviceLabel(state).equals("ESP báo bật"));
        }
        check(NoticeRules.category("diseased").equals(NoticeRules.PLANT));
        check(NoticeRules.category("harvest_ready").equals(NoticeRules.HARVEST));
        check(NoticeRules.category("soil_dry").equals(NoticeRules.ENVIRONMENT));
        check(NoticeRules.category("sensor_stale").equals(NoticeRules.DEVICE));
        check(NoticeRules.category("leaf_review") == null);
        check(NoticeRules.identity("harvest_peak").equals(NoticeRules.identity("harvest_ready")));
        check(NoticeRules.fresh(Set.of("diseased", "harvest"), Set.of("harvest"))
                .equals(Set.of("diseased")));
        check(NoticeRules.fresh(Set.of("harvest"), Set.of("harvest")).isEmpty());
        System.out.println("OK: 10000 generated cases, 5 rejected URLs, 32 health combinations");
    }
}
