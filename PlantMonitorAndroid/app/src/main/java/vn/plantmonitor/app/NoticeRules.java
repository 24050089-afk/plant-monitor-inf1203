package vn.plantmonitor.app;

import java.util.HashSet;
import java.util.Set;

final class NoticeRules {
    static final String PLANT = "plant";
    static final String HARVEST = "harvest";
    static final String ENVIRONMENT = "environment";
    static final String DEVICE = "device";

    private NoticeRules() {}

    static String category(String code) {
        if ("diseased".equals(code)) return PLANT;
        if ("harvest_ready".equals(code) || "harvest_peak".equals(code)) return HARVEST;
        if ("soil_dry".equals(code) || "air_hot".equals(code) || "air_humid".equals(code))
            return ENVIRONMENT;
        if ("sensor_stale".equals(code) || "sensor_missing".equals(code) ||
                "camera_unavailable".equals(code) || "image_unclear".equals(code) ||
                "23".equals(code) || "24".equals(code) || "25".equals(code) ||
                "26".equals(code) || "27".equals(code) || "28".equals(code))
            return DEVICE;
        return null;
    }

    static String identity(String code) {
        return "harvest_ready".equals(code) || "harvest_peak".equals(code) ? "harvest" : code;
    }

    static Set<String> fresh(Set<String> active, Set<String> previous) {
        Set<String> result = new HashSet<>(active);
        result.removeAll(previous);
        return result;
    }
}
