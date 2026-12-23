"""Labelled multilingual corpus for training and held-out evaluation.

Every topic has two facts per language, so a topic's other fact is a hard
negative: it shares vocabulary with the question but does not answer it.
Synthetic text written for this project; it contains no customer data.
"""
from collections import namedtuple

Case = namedtuple("Case", "language topic question gold corpus")
LANGUAGES = ("en", "zh", "ja", "ko")

# topic: language -> passage A | question A | passage B | question B
TOPICS = {
"returns": {
 "en": "Products may be returned within 30 days of purchase.|How long do customers have to return a product?|Returned products must include the original receipt.|What must be included with a returned product?",
 "zh": "商品可在购买后三十天内退货。|顾客有多长时间可以退货？|退回的商品必须附上原始收据。|退回商品时必须附上什么？",
 "ja": "商品は購入後三十日以内に返品できます。|商品の返品はいつまで可能ですか？|返品する商品には元の領収書を添付してください。|返品する商品に何を添付しますか？",
 "ko": "상품은 구매 후 30일 이내에 반품할 수 있습니다.|상품은 언제까지 반품할 수 있습니까?|반품하는 상품에는 원본 영수증을 동봉해야 합니다.|반품하는 상품에 무엇을 동봉해야 합니까?"},
"backup": {
 "en": "Database backups run every night at 02:00.|When do database backups run?|Database backups are encrypted with a separate key.|How are database backups protected?",
 "zh": "数据库备份每晚两点运行。|数据库备份什么时候运行？|数据库备份使用独立密钥加密。|数据库备份如何受到保护？",
 "ja": "データベースのバックアップは毎晩二時に実行されます。|データベースのバックアップはいつ実行されますか？|データベースのバックアップは別の鍵で暗号化されます。|データベースのバックアップはどのように保護されますか？",
 "ko": "데이터베이스 백업은 매일 밤 두 시에 실행됩니다.|데이터베이스 백업은 언제 실행됩니까?|데이터베이스 백업은 별도의 키로 암호화됩니다.|데이터베이스 백업은 어떻게 보호됩니까?"},
"forklift": {
 "en": "Forklift operators must hold a valid licence.|What must forklift operators hold?|Forklifts are inspected before every shift.|When are forklifts inspected?",
 "zh": "叉车操作员必须持有有效执照。|叉车操作员必须持有什么？|叉车在每次轮班前接受检查。|叉车何时接受检查？",
 "ja": "フォークリフトの運転者は有効な免許が必要です。|フォークリフトの運転者には何が必要ですか？|フォークリフトは毎回の勤務前に点検されます。|フォークリフトはいつ点検されますか？",
 "ko": "지게차 운전자는 유효한 면허가 있어야 합니다.|지게차 운전자는 무엇이 있어야 합니까?|지게차는 매 근무 전에 점검합니다.|지게차는 언제 점검합니까?"},
"leave": {
 "en": "Employees receive 18 days of annual leave.|How many days of annual leave do employees receive?|Annual leave requests are approved by the line manager.|Who approves annual leave requests?",
 "zh": "员工每年享有十八天年假。|员工每年享有多少天年假？|年假申请由直属经理批准。|年假申请由谁批准？",
 "ja": "従業員には年間十八日の有給休暇があります。|従業員の有給休暇は年間何日ですか？|有給休暇の申請は直属の上司が承認します。|有給休暇の申請は誰が承認しますか？",
 "ko": "직원은 연간 18일의 연차 휴가를 받습니다.|직원은 연차 휴가를 며칠 받습니까?|연차 휴가 신청은 직속 관리자가 승인합니다.|연차 휴가 신청은 누가 승인합니까?"},
"sensor": {
 "en": "The temperature sensor reports every ten seconds.|How often does the temperature sensor report?|The temperature sensor is mounted beside the main pump.|Where is the temperature sensor mounted?",
 "zh": "温度传感器每十秒报告一次。|温度传感器多久报告一次？|温度传感器安装在主泵旁边。|温度传感器安装在哪里？",
 "ja": "温度センサーは十秒ごとに報告します。|温度センサーはどのくらいの頻度で報告しますか？|温度センサーは主ポンプの横に設置されています。|温度センサーはどこに設置されていますか？",
 "ko": "온도 센서는 10초마다 보고합니다.|온도 센서는 얼마나 자주 보고합니까?|온도 센서는 주 펌프 옆에 설치되어 있습니다.|온도 센서는 어디에 설치되어 있습니까?"},
"invoice": {
 "en": "Invoices are payable within 45 days.|When are invoices payable?|Invoices are sent to the finance mailbox.|Where are invoices sent?",
 "zh": "发票须在四十五天内付款。|发票须在多久内付款？|发票发送至财务邮箱。|发票发送到哪里？",
 "ja": "請求書は四十五日以内に支払います。|請求書はいつまでに支払いますか？|請求書は経理のメールボックスに送付します。|請求書はどこに送付しますか？",
 "ko": "청구서는 45일 이내에 지급해야 합니다.|청구서는 언제까지 지급해야 합니까?|청구서는 재무 메일함으로 보냅니다.|청구서는 어디로 보냅니까?"},
"access": {
 "en": "Visitors enter through the north gate.|Which gate do visitors enter through?|Visitors must wear a yellow badge.|What must visitors wear?",
 "zh": "访客从北门进入。|访客从哪个门进入？|访客必须佩戴黄色徽章。|访客必须佩戴什么？",
 "ja": "訪問者は北門から入ります。|訪問者はどの門から入りますか？|訪問者は黄色のバッジを着用します。|訪問者は何を着用しますか？",
 "ko": "방문객은 북문으로 들어갑니다.|방문객은 어느 문으로 들어갑니까?|방문객은 노란색 배지를 착용해야 합니다.|방문객은 무엇을 착용해야 합니까?"},
"password": {
 "en": "Passwords must contain at least sixteen characters.|How many characters must passwords contain?|Passwords are reset by the service desk.|Who resets passwords?",
 "zh": "密码必须至少包含十六个字符。|密码必须至少包含多少个字符？|密码由服务台重置。|密码由谁重置？",
 "ja": "パスワードは十六文字以上でなければなりません。|パスワードは何文字以上必要ですか？|パスワードはサービスデスクが再設定します。|パスワードは誰が再設定しますか？",
 "ko": "비밀번호는 16자 이상이어야 합니다.|비밀번호는 몇 자 이상이어야 합니까?|비밀번호는 서비스 데스크에서 재설정합니다.|비밀번호는 어디에서 재설정합니까?"},
"warranty": {
 "en": "The compressor warranty lasts two years.|How long does the compressor warranty last?|The compressor warranty excludes water damage.|What does the compressor warranty exclude?",
 "zh": "压缩机保修期为两年。|压缩机保修期有多长？|压缩机保修不包括水损。|压缩机保修不包括什么？",
 "ja": "圧縮機の保証期間は二年です。|圧縮機の保証期間はどのくらいですか？|圧縮機の保証は水害を対象外とします。|圧縮機の保証は何を対象外としますか？",
 "ko": "압축기 보증 기간은 2년입니다.|압축기 보증 기간은 얼마입니까?|압축기 보증은 침수 피해를 제외합니다.|압축기 보증은 무엇을 제외합니까?"},
"training": {
 "en": "Safety training is held on the first Monday of each month.|When is safety training held?|Safety training is delivered by an external instructor.|Who delivers safety training?",
 "zh": "安全培训在每月第一个星期一举行。|安全培训何时举行？|安全培训由外部讲师授课。|安全培训由谁授课？",
 "ja": "安全研修は毎月第一月曜日に開催されます。|安全研修はいつ開催されますか？|安全研修は外部講師が担当します。|安全研修は誰が担当しますか？",
 "ko": "안전 교육은 매월 첫째 월요일에 열립니다.|안전 교육은 언제 열립니까?|안전 교육은 외부 강사가 진행합니다.|안전 교육은 누가 진행합니까?"},
}
UNKNOWN = {
 "en": ("What is the chief executive's name?", "Which airline flies to Lisbon?", "What colour is the office cat?"),
 "zh": ("总裁叫什么名字？", "哪家航空公司飞往里斯本？", "办公室的猫是什么颜色？"),
 "ja": ("社長の名前は何ですか？", "リスボン行きの航空会社はどこですか？", "事務所の猫は何色ですか？"),
 "ko": ("대표의 이름은 무엇입니까?", "리스본행 항공사는 어디입니까?", "사무실 고양이는 무슨 색입니까?"),
}

PASSAGES = {}   # passage id -> (language, topic, text)
CASES = []
for _topic, _rows in TOPICS.items():
    for _lang in LANGUAGES:
        _a, _qa, _b, _qb = _rows[_lang].split("|")
        for _slot, _text, _question in (("a", _a, _qa), ("b", _b, _qb)):
            PASSAGES[f"{_topic}-{_slot}-{_lang}"] = (_lang, _topic, _text)
            CASES.append(Case(_lang, _topic, _question, f"{_topic}-{_slot}-{_lang}", _lang))
            if _lang != "en":  # The same question asked against English documents only.
                CASES.append(Case(_lang, _topic, _question, f"{_topic}-{_slot}-en", "en"))
for _lang, _questions in UNKNOWN.items():
    CASES.extend(Case(_lang, None, q, None, _lang) for q in _questions)


def corpus(language):
    """Passages visible to a case, as (id, text) in a stable order."""
    return [(key, text) for key, (lang, _, text) in PASSAGES.items() if lang == language]
