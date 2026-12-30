package vn.plantmonitor.app;

import java.net.URI;

final class Rules {
    static boolean validToken(String value) {
        return value.matches("[!-~]{32,512}");
    }

    static boolean current(boolean active, long generation, long request) {
        return active && generation == request;
    }

    static String stationLabel(int pin) {
        return switch (pin) {
            case 7 -> "Mô hình 1 · Cảm biến đất GPIO7";
            case 18 -> "Mô hình 2 · Cảm biến đất GPIO18";
            default -> "ESP32-S3 · Chưa xác nhận chân đất";
        };
    }

    static String deviceLabel(String state) {
        return switch (state) {
            case "on" -> "ESP báo bật";
            case "starting" -> "Chờ ESP xác nhận";
            case "stopping" -> "Đang chờ tắt";
            case "off" -> "Đã tắt";
            case "offline" -> "ESP32 chưa kết nối";
            case "unsupported" -> "Cần cập nhật firmware";
            case "fault" -> "Lỗi điều khiển";
            default -> "Chưa xác định";
        };
    }

    static String health(boolean model, boolean fresh, boolean warning, int sick, int healthy) {
        if (!model) return "Chưa nhận diện bệnh lá";
        if (!fresh) return "Chưa đủ dữ liệu";
        if (warning) return "Có dấu hiệu bệnh";
        if (sick > 0) return "Đang kiểm tra dấu hiệu";
        return healthy > 0 ? "Có vùng lá khỏe" : "Chưa đủ dữ liệu";
    }

    static String validateBaseUrl(String input) {
        try {
            String address = input.trim();
            URI uri = new URI(address.matches("[0-9.]+") ? "http://" + address + ":8767" : address);
            String path = uri.getRawPath();
            String host = uri.getHost();
            if (!"http".equalsIgnoreCase(uri.getScheme()) || !isPrivateIpv4(host) && !"127.0.0.1".equals(host) || uri.getPort() != 8767 ||
                    uri.getRawUserInfo() != null || uri.getRawQuery() != null || uri.getRawFragment() != null ||
                    (path != null && !path.isEmpty() && !"/".equals(path)))
                throw new IllegalArgumentException("Nhập IP mạng nội bộ của máy tính và cổng 8767.");
            return "http://" + host + ":8767/";
        } catch (Exception error) {
            throw new IllegalArgumentException("Địa chỉ cần dạng http://192.168.1.10:8767");
        }
    }

    private static boolean isPrivateIpv4(String host) {
        if (host == null) return false;
        String[] parts = host.split("\\.", -1);
        if (parts.length != 4) return false;
        int[] value = new int[4];
        try {
            for (int i = 0; i < 4; i++) {
                if (parts[i].isEmpty() || parts[i].length() > 3) return false;
                for (int j = 0; j < parts[i].length(); j++) if (!Character.isDigit(parts[i].charAt(j))) return false;
                value[i] = Integer.parseInt(parts[i]);
                if (value[i] > 255) return false;
            }
        } catch (NumberFormatException error) { return false; }
        return value[0] == 10 || (value[0] == 172 && value[1] >= 16 && value[1] <= 31) ||
                (value[0] == 192 && value[1] == 168);
    }

}
