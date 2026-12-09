"""소개 카드뉴스 7장(1080x1350 JPEG)을 만든다. 사용: worker/.venv/bin/python devlog/scripts/intro_cards.py <저장소 루트> <출력 폴더>"""
import sys
from PIL import Image, ImageDraw, ImageFont
root = sys.argv[1]; out = sys.argv[2]
FONT = f"{root}/worker/assets/fonts/Pretendard-ExtraBold.otf"
W, H = 1080, 1350
BG = (20, 21, 26); FG = (245, 245, 245); SUB = (190, 192, 200); Y = (242, 193, 78)
slides = [
 ("긴 영상, 숏츠로\n다시 자르느라\n지치셨죠?", "그 일을 대신하는 서비스를\n혼자 만들고 있어요"),
 ("숏츠 하나에\n몇 시간", "볼만한 구간 찾고, 세로로 자르고,\n자막 달고, 제목 고민하고.\n영상 한 편마다 반복이에요."),
 ("긴 영상 하나만\n올리세요", "CutPick이 원본이 궁금해지는 장면을\n골라 세로 숏폼으로 편집해요."),
 ("말은 자막으로,\n핵심은 훅 제목으로", "영상 속 말을 받아 적어 두 줄 자막으로,\n맨 위엔 눈길 끄는 제목을 붙여요.\n제목은 직접 고칠 수도 있어요."),
 ("말 없는\n브이로그도", "풍경·여행 영상은 장면을 직접 보고 골라\n예고편처럼 이어 붙여요."),
 ("신경 쓰이는\n부분까지", "주인공이 아닌 사람 얼굴은 흐리게.\n아이폰 영상도 색이 바래지 않게.\n끝에는 \"전체 영상이 궁금하다면\" 안내까지."),
 ("매일 조금씩\n나아지는 중", "오늘 뭐가 달라졌는지 매일 숏츠로 기록해요.\n팔로우하고 같이 지켜봐 주세요"),
]
logo = Image.open(f"{root}/frontend/app/icon.png").convert("RGBA").resize((96, 96), Image.LANCZOS)
ft = ImageFont.truetype(FONT, 92); fs = ImageFont.truetype(FONT, 40); fn = ImageFont.truetype(FONT, 34)
for i, (title, body) in enumerate(slides, 1):
    im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
    im.paste(logo, (80, 80), logo)
    d.text((196, 104), "CutPick", font=fn, fill=FG)
    d.text((W - 80, 104), f"{i}/{len(slides)}", font=fn, fill=SUB, anchor="ra")
    d.rectangle((80, 480, 200, 492), fill=Y)
    d.multiline_text((80, 540), title, font=ft, fill=FG, spacing=24)
    tb = d.multiline_textbbox((80, 540), title, font=ft, spacing=24)
    d.multiline_text((80, tb[3] + 80), body, font=fs, fill=SUB, spacing=20)
    if i == len(slides):
        d.text((80, H - 140), "@cutpick.devlog", font=fs, fill=Y)
    im.save(f"{out}/card-{i:02d}.jpg", quality=92)
