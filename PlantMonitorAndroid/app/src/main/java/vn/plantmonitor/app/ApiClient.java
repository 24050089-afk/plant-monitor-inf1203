package vn.plantmonitor.app;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;

final class ApiClient {
    static final class Unauthorized extends IOException {
        Unauthorized() { super("Mã truy cập không đúng hoặc đã thay đổi."); }
    }

    static JSONObject history(String url, String token, String range) throws Exception {
        byte[] bytes = request(url+"api/history?range="+range, token, 512_000, null);
        return new JSONObject(new String(bytes, java.nio.charset.StandardCharsets.UTF_8));
    }

    static JSONObject status(String url, String token) throws Exception {
        return new JSONObject(new String(request(url+"api/status", token, 512_000, null), java.nio.charset.StandardCharsets.UTF_8));
    }

    static final class FrameCache { String tag; }

    static Bitmap frame(String url, String token, FrameCache cache) throws IOException {
        byte[] data = request(url+"api/camera", token, 5_000_000, cache);
        if (data == null) return null;
        Bitmap image = BitmapFactory.decodeByteArray(data, 0, data.length);
        if (image == null) throw new IOException("Không đọc được ảnh");
        return image;
    }

    private static byte[] request(String address, String token, int limit, FrameCache cache) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) new URL(address).openConnection();
        connection.setInstanceFollowRedirects(false);
        connection.setRequestProperty("Authorization", "Bearer " + token);
        connection.setRequestProperty("Accept", "application/json, image/jpeg");
        connection.setConnectTimeout(3000);
        connection.setReadTimeout(3000);
        connection.setUseCaches(false);
        if (cache != null && cache.tag != null) connection.setRequestProperty("If-None-Match", cache.tag);
        try {
            int code = connection.getResponseCode();
            if (code == 304 && cache != null && cache.tag != null) return null;
            if (code == 401) throw new Unauthorized();
            if (code != 200) throw new IOException("Máy chủ trả HTTP " + code);
            try (InputStream stream = connection.getInputStream(); ByteArrayOutputStream output = new ByteArrayOutputStream()) {
                byte[] buffer = new byte[8192];
                int read;
                while ((read = stream.read(buffer)) != -1) {
                    if (output.size() + read > limit) throw new IOException("Dữ liệu từ máy chủ quá lớn");
                    output.write(buffer, 0, read);
                }
                if (cache != null) cache.tag = connection.getHeaderField("ETag");
                return output.toByteArray();
            }
        } finally {
            connection.disconnect();
        }
    }
}
