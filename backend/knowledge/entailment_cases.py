"""Synthetic claim/passage pairs for calibrating the optional verifier.

Written for this project and labelled by its authoring tool, not by independent
human reviewers.
"""
# language: ((passage, supported, contradicted, insufficient), ...)
_GROUPS = {
    "en": (("SKU-42 is made by Tanaka Industrial in Osaka.", "Tanaka Industrial manufactures SKU-42.", "SKU-42 is made in Tokyo by Sato Works.", "Tanaka Industrial exports SKU-42 to Korea."),
           ("Refunds are paid within 14 days of the return.", "After a return, the refund arrives within 14 days.", "A refund takes longer than 14 days.", "Refunds of 14 days include shipping costs."),
           ("The clinic opens at 9 on weekdays and is closed on Sundays.", "The clinic is closed on Sundays.", "The clinic is open every Sunday, closed on weekdays.", "The clinic closed early last Sunday."),
           ("Mei Lin leads the harbour project and Arun Rao handles its budget.", "Arun Rao is in charge of the harbour project's budget.", "Mei Lin handles the budget of the harbour project.", "Arun Rao joined the harbour project last year.")),
    "zh": (("SKU-42由田中工业在大阪生产。", "田中工业制造SKU-42。", "SKU-42由佐藤工厂在东京生产。", "田中工业向韩国出口SKU-42。"),
           ("退货后14天内退款。", "退货之后，14天内会收到退款。", "退款需要超过14天。", "14天内的退款包括运费。"),
           ("诊所工作日9点开门，周日休息。", "诊所周日关门。", "诊所每周日营业，工作日休息。", "上周日诊所提前关门。"),
           ("林美负责港口项目，阿伦管理该项目的预算。", "港口项目的预算由阿伦负责。", "林美管理港口项目的预算。", "阿伦去年加入港口项目。")),
    "ja": (("SKU-42は田中工業が大阪で製造しています。", "田中工業がSKU-42を作っています。", "SKU-42は佐藤製作所が東京で製造しています。", "田中工業はSKU-42を韓国に輸出しています。"),
           ("返品後14日以内に返金します。", "返品すると14日以内に返金されます。", "返金には14日より長くかかります。", "14日以内の返金には送料が含まれます。"),
           ("診療所は平日9時に開き、日曜は休みです。", "診療所は日曜に閉まっています。", "診療所は毎週日曜に開き、平日は休みです。", "先週の日曜、診療所は早く閉まりました。"),
           ("林さんが港湾プロジェクトを率い、アルンさんが予算を管理します。", "港湾プロジェクトの予算はアルンさんの担当です。", "林さんが港湾プロジェクトの予算を管理します。", "アルンさんは昨年プロジェクトに参加しました。")),
    "ko": (("SKU-42는 다나카공업이 오사카에서 생산합니다.", "다나카공업이 SKU-42를 만듭니다.", "SKU-42는 사토공장이 도쿄에서 생산합니다.", "다나카공업은 SKU-42를 한국에 수출합니다."),
           ("반품 후 14일 이내에 환불됩니다.", "반품하면 14일 안에 환불받습니다.", "환불에는 14일보다 오래 걸립니다.", "14일 이내 환불에는 배송비가 포함됩니다."),
           ("진료소는 평일 9시에 열고 일요일에는 쉽니다.", "진료소는 일요일에 문을 닫습니다.", "진료소는 매주 일요일에 열고 평일에 쉽니다.", "지난 일요일 진료소는 일찍 문을 닫았습니다."),
           ("임미가 항만 사업을 이끌고 아룬이 예산을 관리합니다.", "항만 사업의 예산은 아룬이 맡습니다.", "임미가 항만 사업의 예산을 관리합니다.", "아룬은 작년에 항만 사업에 합류했습니다.")),
}
CASES = [dict(language=language, passage=row[0], claim=claim, label=label)
         for language, rows in _GROUPS.items() for row in rows
         for label, claim in zip(("supported", "contradicted", "insufficient"), row[1:])]
