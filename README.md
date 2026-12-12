# Pakklip

สตูดิโอทำคลิปปักตะกร้า Shopee ที่เรนเดอร์จากภาพสินค้าจริง เขียนสคริปต์ภาษาไทย แล้วตั้งเวลาโพสต์ได้ในที่เดียว

Live: [https://affiliate.nutthawut.dev](https://affiliate.nutthawut.dev)

บัญชีทดลองอยู่ที่หน้าเข้าสู่ระบบ (`demo@pakklip.app` / `pakklip-demo`) ใช้ค้นสินค้าตัวอย่าง เรนเดอร์คลิป 8 วินาที และดูแดชบอร์ดได้ทันที

![Pakklip landing](docs/images/hero-banner.png)

## ทำอะไรได้

- หน้าแรกพร้อมเครื่องคิดต้นทุนคลิปต่อเดือน และแพ็กเกจทดลองใช้ / Creator / Agency
- สมัครสมาชิกและเข้าสู่ระบบ แยกโควตาตามแพ็กเกจ
- ค้นสินค้าจาก Shopee Affiliate Open API เมื่อใส่ App ID แล้ว ถ้ายังไม่มีคีย์จะค้นจากคลังตัวอย่างในระบบ
- ให้คะแนนโอกาสจากค่าคอม ยอดขาย และเรตติ้ง แล้วสร้างลิงก์สั้น `/go/{code}` สำหรับวัดคลิก
- เขียนสคริปต์ช่วงหยุดนิ้ว ปัญหา หลักฐาน และชวนกดตะกร้า แก้เองได้ก่อนเรนเดอร์
- เลือกเครื่องเรนเดอร์เรียงจากถูกไปแพง พร้อมราคาประเมินต่อคลิป 8 วินาที
- เรนเดอร์คลิปจริงด้วย FFmpeg จากภาพสินค้า ซับไตเติล และเสียงพากย์ไทย (Edge TTS) ขนาด 9:16, 1:1, 4:5 หรือ 16:9
- คิวงานเบื้องหลัง อัปเดตความคืบหน้าผ่าน Server-Sent Events
- ปฏิทินตั้งเวลาโพสต์ TikTok, Reels, Shorts และ Shopee Video ถ้ายังไม่เชื่อมโทเคน ระบบจะไม่สร้างโพสต์ปลอม
- แดชบอร์ด Chart.js เทียบค่าคอมกับต้นทุน และบันทึกยอดจริงเองได้
- ตู้คีย์ API เข้ารหัส AES-256-GCM ก่อนลง MariaDB
- หน้าแอดมินปรับแพ็กเกจ เครดิต ราคาเครื่องเรนเดอร์ และดูบันทึกการใช้งาน

## ภาพจากระบบที่รันจริง

| สตูดิโอ | ผลลัพธ์ |
| --- | --- |
| ![studio](docs/images/studio.png) | ![analytics](docs/images/analytics.png) |

ภาพสินค้าในคลังตัวอย่าง

![tumbler](docs/images/product-tumbler.jpg)
![earbuds](docs/images/product-earbuds.jpg)
![serum](docs/images/product-serum.jpg)
![lamp](docs/images/product-lamp.jpg)

## สแตก

Python, FastAPI, Jinja, MariaDB, Chart.js, FFmpeg, Edge TTS

บนเซิร์ฟเวอร์โปรดักชัน คิวงานใช้ MariaDB ไม่ได้ใช้ Redis เพื่อไม่ต้องเพิ่มบริการอีกตัว เรนเดอร์ทีละคลิป

## รันในเครื่อง

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

ใส่รหัส MariaDB ใน `.env` แล้วสร้างฐาน `shopee_affiliate` จากนั้น

```bash
uvicorn app.main:app --reload --port 8010
```

ตารางถูกสร้างเองตอนแอปสตาร์ท ไฟล์ `.env` ไม่ถูกคอมมิต

## สิ่งที่ต้องมีคีย์ถึงจะยิงของจริง

| งาน | คีย์ |
| --- | --- |
| ค้นสินค้าและลิงก์แอฟฟิลิเอตจาก Shopee | Shopee Affiliate App ID + Secret |
| ให้ Gemini เขียนสคริปต์ | Google AI Studio |
| เรนเดอร์ Veo, Luma, Kling | คีย์ของผู้ให้บริการนั้น |
| โพสต์ขึ้นช่อง | โทเคน TikTok, Meta หรือ YouTube |

สูตร Hybrid FFmpeg ทำงานได้โดยไม่ต้องมีคีย์ และเป็นคลิปที่เซิร์ฟเวอร์นี้เรนเดอร์ให้เสร็จจริง เครื่องเรนเดอร์ตัวอื่นแสดงราคาและให้เลือกไว้ก่อน ถ้ายังไม่มีไฟล์จาก API นั้น ระบบจะเรนเดอร์สูตรภาพสินค้าจริงให้แทน แล้วหัก 1 เครดิต

## โปรดักชัน

บริการ systemd ชื่อ `pakklip` ฟังที่ `127.0.0.1:8010` Nginx ส่ง `affiliate.nutthawut.dev` เข้าพอร์ตนี้พร้อมใบรับรอง Let's Encrypt ฐานข้อมูลชื่อ `shopee_affiliate` อยู่บน MariaDB ของเครื่องเดียวกันกับ `db.nutthawut.dev`
