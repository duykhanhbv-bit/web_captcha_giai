# web_captcha_giai

Hệ thống tự động giải mã CAPTCHA cho simulator **https://gialapcaptcha.web.app/**
(phiên bản cuối **v2.0** — dựng lại toàn bộ sau khi site nâng cấp bỏ cơ chế
đáp án phía trình duyệt khiến v1.x không còn dùng được).

## Cơ chế hoạt động (v2.0)

1. **Bắt đề**: trang tải đề từ `bank/c/<key>.json` (static, công khai). Trình
   gắn listener Playwright bắt mọi response `bank/c/*.json` → có nguyên bản đề
   (ảnh, toạ độ, shard, key) mà không cần đụng vào code trang.
2. **Giải offline** theo từng loại:

   | Loại | Phương pháp |
   |------|-------------|
   | text | PaddleOCR + biến thể nhầm ký tự, độ dài = `data.length` |
   | math | PaddleOCR 2x/3x + parser recursive-descent |
   | slider | "Lỗ" trên ảnh nền (dilate + flood-fill) → mép trái piece; kéo `#sliderHandle` |
   | image_grid | silhouette + vector 24×24 + mẫu T2 (`grid_side.json`) |
   | sequence | mask theo màu prompt, component + hoán vị, biến thể tâm/bbox |
   | audio | đếm run sóng thấp trên từng segment RMS |
   | random | giải theo type thật bên trong đề bắt được |

3. **Oracle ngoài lề**: Firestore Security Rules — 404 NOT_FOUND = ĐÚNG,
   403 insufficient permissions = SAI. Chỉ nộp đáp án đã confirm RIGHT; simulator
   bắt buộc trả MISMATCH 1–3 lần đầu và rotate đề → vòng lặp giải lại tự xử lý.

## Cách dùng

```bat
giaima.bat                  (mặc định: 1 lượt — đủ 7 loại, mỗi loại 1 lần, rồi thoát)
giaima.bat --so-luong 3     (3 captcha, luân phiên 7 loại)
giaima.bat --loai slider    (chỉ loại slider)
giaima.bat --headless       (ẩn cửa sổ trình duyệt)
```

Hoặc chạy trực tiếp: `python giaima_v2.0.py [...]`.

Cờ khác: `--max-rounds 12`, `--max-captchas 100`, `--timeout 15`, `--url URL`.

**Exit code**: 0 thành công | 1 giải thất bại | 2 lỗi không mong muốn | 130 Ctrl+C.

## Đầu ra

Mỗi captcha giải thành công lưu **đúng 1 ảnh** vào `ket_qua/`:
`xacnhan_<số>_<ts>.png` — nửa trái: cổng + đề trước xử lý; nửa phải: thông báo
thành công; kèm nhãn, kẻ phân cách và stamp thời gian.

## Yêu cầu

- Python 3.10+; các gói: `playwright` (chromium), `paddleocr` (+ paddlepaddle),
  `Pillow`, `numpy`, `opencv-python`, `scipy`.
- `grid_side.json` (mẫu T2 cho image_grid) phải nằm cùng thư mục script.

## Cấu trúc kho

- `giaima_v2.0.py` — solver cuối (một tệp duy nhất).
- `giaima.bat` — launcher ASCII (chcp 65001, chuyển tiếp `%*`).
- `grid_side.json` — mẫu T2 cho image_grid.
- `web.txt` — địa chỉ cổng captcha.
- `TASKS.md` — nhật ký nhiệm vụ của dự án.
- `ket_qua/`, `*.log`, `__pycache__/` — sản phẩm sinh ra, không nằm trong git.