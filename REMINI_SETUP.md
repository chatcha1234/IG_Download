# Remini Upscaler Setup (Playwright — ไม่ต้องใช้ API Key)

ใช้ Playwright ควบคุม Remini Web (app.remini.ai) โดยตรง เหมือนที่เราทำกับ Instagram

## 1. ติดตั้ง Dependencies

```bash
pip install playwright
playwright install
```

## 2. วิธีใช้

### ครั้งแรก — ต้องล็อกอิน (เปิดเบราว์เซอร์ให้เห็น)
```bash
python remini_upscaler.py \
    --input-dir downloads \
    --output-dir upscaled \
    --no-headless
```
- เบราว์เซอร์จะเปิดขึ้น → ล็อกอิน Remini ด้วยมือ
- Session จะถูกเซฟไว้ที่ `.remini-session/`
- ครั้งต่อไปไม่ต้องล็อกอินอีก

### ครั้งต่อไป — ใช้ session เดิม + resume
```bash
python remini_upscaler.py \
    --input-dir downloads \
    --output-dir upscaled \
    --resume \
    --headless
```

### Dry Run (ดูว่าจะ upscale อะไรบ้าง)
```bash
python remini_upscaler.py \
    --input-dir downloads \
    --output-dir upscaled \
    --dry-run
```

### จำกัดจำนวนรูป (ทดสอบ)
```bash
python remini_upscaler.py \
    --input-dir downloads \
    --output-dir upscaled \
    --max-images 5 \
    --no-headless
```

## Options

| Option | Default | Description |
|--------|---------|-------------|
| `--input-dir` | `downloads` | โฟลเดอร์รูปต้นฉบับ |
| `--output-dir` | `upscaled` | โฟลเดอร์เซฟรูป upscaled |
| `--session-dir` | `.remini-session` | โฟลเดอร์เก็บ session |
| `--delay` | `3.0` | หน่วงเวลาระหว่างรูป (วินาที) |
| `--timeout` | `120` | รอ enhancement สูงสุดกี่วินาที |
| `--resume` | False | ข้ามรูปที่ทำไปแล้ว |
| `--dry-run` | False | แสดงรายการที่จะทำ |
| `--headless` | False | ซ่อนเบราว์เซอร์ |
| `--max-images` | 0 | จำกัดจำนวนรูป (0 = ไม่จำกัด) |

## Output Structure

```
upscaled/
├── account1/
│   ├── 2025-03-15_ABCDE_01.jpg  (upscaled)
│   └── ...
├── account2/
│   └── ...
└── ...
```

## วิธีทำงาน

1. เปิดเบราว์เซอร์ไปที่ `app.remini.ai`
2. ถ้าไม่มี session → รอให้ user ล็อกอินด้วยมือ (5 นาที)
3. วนลูปทุกรูป:
   - เปิดหน้า Remini ใหม่
   - อัพโหลดรูปผ่าน `<input type="file">`
   - กด Enhance
   - รอผลลัพธ์ → กด Download
   - เซฟไฟล์ลง output directory
4. เซฟ session ทุก 10 รูป

## Anti-detection (เหมือน Instagram script)

- `--disable-blink-features=AutomationControlled`
- ลบ `navigator.webdriver`
- ใช้ user-agent ของ Chrome จริง
- Session persistence

## Troubleshooting

### "Cannot find file upload input"
- Remini อาจเปลี่ยน DOM → ต้องอัพเดท selector
- ลองรันแบบ `--no-headless` เพื่อดูหน้าเว็บ

### Session หมดอายุ
- ลบ `.remini-session/` แล้วล็อกอินใหม่

### Timeout
- เพิ่ม `--timeout 180` สำหรับรูปใหญ่
- เพิ่ม `--delay 5.0` ถ้าโดน rate limit

### Free account limit
- Remini ฟรีอาจจำกัดจำนวนรูป/วัน
- ใช้ `--resume` เพื่อทำต่อวันถัดไป
