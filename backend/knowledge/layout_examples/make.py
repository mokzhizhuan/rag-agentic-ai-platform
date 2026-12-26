"""Draws the scanned examples used by the tests. All content is invented.

    python make.py /path/to/NotoSansCJK-Regular.ttc

Only needed to change them; the pictures are kept in this folder.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE, FONT = Path(__file__).parent, sys.argv[1]


def page(lines=(), table=None, name="", turn=0, merged=0, size=(1240, 900)):
    image = Image.new("L", size, 255)
    draw, font = ImageDraw.Draw(image), ImageFont.truetype(FONT, 34)
    y = 60
    for line in lines:
        draw.text((80, y), line, font=font, fill=20)
        y += 62
    if table:
        width, height, top = (size[0] - 160) // len(table[0]), 74, y + 20
        for r in range(len(table) + 1):
            draw.line((80, top + r * height, 80 + width * len(table[0]), top + r * height), fill=0, width=3)
        for r, row in enumerate(table):
            for c, cell in enumerate(row):
                if not (merged and r == 0 and c > 1):  # The first header may span the other columns.
                    draw.line((80 + c * width, top + r * height, 80 + c * width, top + (r + 1) * height), fill=0, width=3)
                    draw.text((96 + c * width, top + r * height + 14), cell, font=font, fill=20)
            draw.line((80 + len(row) * width, top + r * height, 80 + len(row) * width, top + (r + 1) * height), fill=0, width=3)
    if turn:
        image = image.rotate(turn, expand=True, fillcolor=255)
    image.convert("1").save(HERE / name, optimize=True)


page(["Inspection report", "The boiler BX-41 was inspected on 4 March 2026.", "Its safety valve opens at 6 bar.", "The next inspection is due in 18 months."], name="english.png")
page(["锅炉检查报告", "锅炉BX-42的安全阀在7巴时打开。", "下次检查应在12个月后进行。", "检查人员必须佩戴护目镜。"], name="chinese.png")
page(["ボイラー点検報告書", "ボイラーBX-43の安全弁は8バールで開きます。", "次回の点検は24か月後に行います。", "点検中は保護めがねを着用してください。"], name="japanese.png")
page(["보일러 점검 보고서", "보일러 BX-44의 안전 밸브는 9바에서 열립니다.", "다음 점검은 15개월 뒤에 실시합니다.", "점검 중에는 보안경을 착용해야 합니다."], name="korean.png")
page(["Storage rules", "Keep the solvent CL-60 below 25 degrees Celsius.", "Store it at least 5 metres away from any heater.", "Replace the filter every 90 days."], name="rotated.png", turn=90)
page(["Boiler readings"], [["Boiler", "Pressure (bar)", "Output (kW)"], ["BX-41", "6", "320"], ["BX-45", "11", "450"], ["BX-46", "13", "510"]], name="table.png")
page(["Rental prices"], [["Machine", "Price per day (EUR)", ""], ["", "Weekday", "Weekend"], ["Lift GL-7", "140", "190"], ["Lift GL-9", "175", "230"]], name="merged.png", merged=1)
