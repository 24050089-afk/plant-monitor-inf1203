"""Context for an existing fuzzy decision. Nothing here can arm a motor."""


def context(config, sensor, soil, stage, leaf, counts, quality, priority):
    temp = sensor.get("temperature_c")
    humidity = sensor.get("humidity_pct")
    lux = sensor.get("lux")
    hot = temp is not None and temp >= config.fan_temp_c
    damp = humidity is not None and humidity >= config.fan_humidity_pct
    dry = soil is not None and soil < min(config.dry_trigger_pct, 85)
    moist = soil is not None and not dry
    cases = {}

    if dry and hot:
        cases["01"] = "Đất khô và trời nóng. Kiểm tra đất trước khi tưới từng đợt ngắn, theo dõi cả nhiệt độ."
    if moist and hot:
        cases["02"] = "Đất còn đủ ẩm dù trời nóng. Ưu tiên thông gió, chưa cần tưới."
    if moist and damp:
        cases["03"] = "Đất và không khí đều ẩm. Tạm ngừng tưới và kiểm tra thông gió."
    if dry and damp:
        cases["04"] = "Đất khô nhưng không khí ẩm. Nếu cần tưới, đưa nước vào đất và tránh làm ướt lá."
    if leaf and damp:
        cases["05"] = "Lá bất thường trong lúc không khí ẩm. Kiểm tra mặt dưới lá và cải thiện thông gió."
    if leaf and moist and soil >= 85:
        cases["06"] = "Lá bất thường và đất rất ẩm. Tạm ngừng tưới, kiểm tra lỗ thoát nước của chậu."
    if leaf and moist and soil < 85 and temp is not None and humidity is not None and not hot and not damp:
        cases["07"] = "Chưa thấy đất khô, nhiệt độ hay độ ẩm không khí cao. Kiểm tra sâu, đốm lá và nguyên nhân khác."
    if hot and stage == "flowering":
        cases["08"] = "Cây đang ra hoa khi nhiệt độ cao. Ưu tiên thông gió và theo dõi hoa rụng."
    if dry and stage in ("fruiting", "ripening"):
        cases["09"] = "Cây đang nuôi trái, đất dưới ngưỡng. Kiểm tra độ ẩm quanh rễ và theo dõi sau tưới."
    if stage == "harvest_peak" and counts["chili_ripe"] >= 2:
        cases["10"] = "Nhiều trái đã chuyển màu chín. Kiểm tra cả những trái ngoài khung hình trước khi thu hái."
    if quality in ("soft", "low") and lux is not None and lux < 200:
        cases["11"] = "Ánh sáng yếu và ảnh mờ. Tăng sáng, chỉnh nét rồi chụp lại trước khi đánh giá lá."
    if dry and (hot or damp):
        first = {"PUMP": "Ưu tiên tưới", "FAN": "Ưu tiên thông gió"}.get(priority, "Chờ đủ điều kiện")
        cases["12"] = f"{first}. Chỉ chạy từng thiết bị và đo lại trước khi quyết định bước tiếp theo."
    return cases
