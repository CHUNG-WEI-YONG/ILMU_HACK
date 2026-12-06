import re

WORDS = {"grab":r"food|meal|lunch|breakfast|dinner|rice|noodle|grab|makan|nasi|午餐|晚餐|点餐|鸡饭|米粉|椰浆饭",
         "airasia":r"flight|fly|airasia|penerbangan|terbang|机票|航班",
         "shopee":r"shopee|shopping|tote|bag\b|cable|bottle|beli|购物|充电线|水瓶|包包"}
def terms(s):
    return set(re.findall(r"[a-z0-9]+|[\u3400-\u9fff]",s.lower()))

