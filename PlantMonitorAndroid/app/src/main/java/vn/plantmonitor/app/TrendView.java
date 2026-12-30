package vn.plantmonitor.app;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.view.View;
import org.json.JSONArray;
import org.json.JSONObject;

final class TrendView extends View {
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final String metric;
    private final float scale;
    private JSONArray days;

    TrendView(Context context, String key) {
        super(context);
        metric = key;
        scale = getResources().getDisplayMetrics().density;
        paint.setTextAlign(Paint.Align.CENTER);
    }

    void update(JSONArray points) {
        days = points;
        StringBuilder description = new StringBuilder();
        if (points != null) for (int i = 0; i < points.length(); i++) {
            JSONObject day = points.optJSONObject(i);
            description.append(day.optString("label")).append(" ").append(day.optString(metric, "—")).append(", ");
        }
        setContentDescription(description);
        invalidate();
    }

    @Override protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        int count = days == null ? 0 : days.length();
        float step = getWidth() / (float)Math.max(1, count);
        int tickEvery = Math.max(1, (int)Math.ceil(count / 4.0));
        paint.setTextSize(10 * scale);
        paint.setStrokeWidth(2 * scale);
        paint.setColor(0xffb5cdb9);
        double high = 1, low = 0;
        boolean any = false;
        if (days != null) for (int i = 0; i < days.length(); i++) {
            double value = days.optJSONObject(i).optDouble(metric);
            if (Double.isNaN(value)) continue;
            any = true;
            high = Math.max(high, value);
            low = Math.min(low, value);
        }
        if (!any) {
            canvas.drawText("Chưa có dữ liệu", getWidth()/2f, getHeight()/2f, paint);
            return;
        }
        float previous = Float.NaN, previousX = Float.NaN;
        for (int i = 0; i < count; i++) {
            JSONObject day = days.optJSONObject(i);
            float x = step * (i + 0.5f);
            paint.setColor(0xffb5cdb9);
            boolean tick = i == count - 1 ||
                    (i % tickEvery == 0 && count - 1 - i >= tickEvery / 2.0);
            if (tick) canvas.drawText(day.optString("label"),
                    Math.max(22*scale, Math.min(getWidth()-22*scale, x)), getHeight()-5*scale, paint);
            double value = day.optDouble(metric);
            if (Double.isNaN(value)) {
                previous = previousX = Float.NaN;
                continue;
            }
            float y = scale * (float)(82 - 55 * (value-low)/(high-low));
            paint.setColor(0xffd7f590);
            if (!Float.isNaN(previous)) canvas.drawLine(previousX, previous, x, y, paint);
            canvas.drawCircle(x, y, (count > 12 ? 2 : 3)*scale, paint);
            if (tick) canvas.drawText(day.optString(metric), x, y-8*scale, paint);
            previous = y;previousX = x;
        }
    }
}
