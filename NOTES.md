# Instagram Image Downloader — บันทึกโปรเจค

## สิ่งที่ทำสำเร็จ

### สคริปต์หลัก: `instagram_browser_downloader.py`
- ใช้ **Playwright** (Chromium headless) เปิดเบราว์เซอร์จริงเพื่อดึงรูปจาก Instagram
- **Login** ผ่านหน้าเว็บ → บันทึก session ไว้ที่ `.browser-session/state.json`
- ดึงรูปภาพจากโพสต์ (รวม carousel) — ข้ามวิดีโอและ reels
- กรองตามอายุโพสต์ (`--max-age-days 730` = 2 ปี สำหรับ comp card)
- Resume ได้ — รูปที่โหลดแล้วจะไม่โหลดซ้ำ
- รูปบันทึกแยกโฟลเดอร์ตาม username ใน `downloads/`

### สคริปต์เดิม: `instagram_image_downloader.py` (Legacy)
- ใช้ Instaloader library เรียก API โดยตรง
- **ปัจจุบันใช้ไม่ได้** เพราะ Instagram เปลี่ยน API (GraphQL endpoint broken)
- เก็บไว้เป็น backup กรณี Instaloader ออกเวอร์ชันแก้ไขในอนาคต

## ทำไม Instaloader ใช้ไม่ได้

- Instagram เปลี่ยน backend API → GraphQL search endpoint (`doc_id 26347858941511777`) return `null`
- iPhone API (`i.instagram.com`) โดน block ทั้ง anonymous และ logged-in
- **ทุก library** (Instaloader, gallery-dl, yt-dlp) fail เหมือนกัน ณ มีนาคม 2026
- PR #2533 บน GitHub มี fix แต่ยังไม่ release อย่างเป็นทางการ

## วิธีรันดาวน์โหลดรูป

```bash
cd ~/Coding/instaloader

# 1. เพิ่ม username ใน usernames.txt
echo "nan.arnan" >> usernames.txt

# 2. รันสคริปต์ (ครั้งแรกต้อง login — ครั้งถัดไปใช้ session เดิม)
python instagram_browser_downloader.py \
  --login-username chatcha28001 \
  --max-posts 100 \
  --max-age-days 730

# 3. รูปจะอยู่ใน downloads/<username>/
```

## Options สำคัญ

| Option | Default | คำอธิบาย |
|--------|---------|----------|
| `--max-posts` | 50 | จำนวนโพสต์สูงสุดที่จะสแกนต่อ account |
| `--max-age-days` | 730 | โหลดเฉพาะโพสต์ไม่เกิน N วัน (~2 ปี) |
| `--scroll-delay` | 2.0 | วินาทีระหว่าง scroll หน้าโปรไฟล์ |
| `--download-delay` | 1.0 | วินาทีระหว่างดาวน์โหลดแต่ละรูป |
| `--session-dir` | `.browser-session` | โฟลเดอร์เก็บ cookies/session |
| `--no-headless` | — | แสดงหน้าต่างเบราว์เซอร์ (debug) |

## ข้อควรระวัง

- **ใช้เน็ตบ้านเท่านั้น** — cloud/VPN IP โดน Instagram บล็อก
- **อย่าโหลดเยอะเกินไปในรอบเดียว** — แนะนำ 5-10 accounts/รอบ พัก 30 นาที
- **ถ้าโดน challenge** — เข้าแอป IG กดยืนยัน แล้วรันใหม่
- **Resume ได้** — รันซ้ำคำสั่งเดิม รูปที่มีแล้วจะข้าม

## ผลทดสอบ

- ทดสอบกับ `nan.arnan` → **โหลดสำเร็จ 52 รูปจาก 3 โพสต์**
- รูปอยู่ที่ `downloads/nan.arnan/`
- ขนาดรวม ~19MB

## โครงสร้างไฟล์

```
~/Coding/instaloader/
├── instagram_browser_downloader.py  ← สคริปต์หลัก (Playwright)
├── instagram_image_downloader.py    ← สคริปต์เดิม (Instaloader, legacy)
├── usernames.txt                    ← รายชื่อ IG accounts
├── requirements.txt                 ← dependencies
├── README.md                        ← documentation
├── NOTES.md                         ← ไฟล์นี้
├── .browser-session/                ← session cookies (auto-generated)
└── downloads/                       ← โฟลเดอร์เก็บรูป
    └── nan.arnan/
        ├── DVJSn9-kgj7_01.jpg
        ├── DTGPJEIEuzY_01.jpg
        └── ...
```
