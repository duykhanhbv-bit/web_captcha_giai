# TASKS — web_captcha_giai

## 🔄 Nhiệm Vụ Đang Thực Hiện (In-Progress)
- (hiện không có nhiệm vụ đang thực hiện)

## ✅ Nhiệm Vụ Đã Thực Hiện (Completed)
### Dọn dẹp phiên bản cũ + đóng gói bản hoàn chỉnh để đẩy git
- **Hoàn thành:** 31/12/2026 12:07
- **Kết quả:** Xóa `giaima_v1.0.py`…`v1.5.py` (Drive từng restore lại v1.0 sau
  khi xóa — đã xóa lại + stage cùng lúc), `_ocr_tmp.png`, `__pycache__/`. Repo
  git mới, branch `main`, root commit `795f803` (7 tệp, 1829 dòng):
  `giaima_v2.0.py`, `giaima.bat`, `grid_side.json`, `web.txt`, `README.md`,
  `TASKS.md`, `.gitignore`. Danh tính commit (local repo): SolveCaptch
  <duykhanhbv@gmail.com>.
- **.gitignore:** loại `ket_qua/`, `*.log`, `__pycache__/`, `_ocr_tmp.png`,
  `.agent/`, `anh_dang_fb/` ( các thư mục này vẫn giữ trên đĩa, không vào kho).
- **Đã push:** repo PRIVATE https://github.com/duykhanhbv-bit/web_captcha_giai
  (branch `main`, commit `795f803`) lúc 12:14 ngày 31/12/2026; local ==
  origin/main, tree sạch.

### Tinh gọn đầu ra: đúng 1 ảnh ghép mỗi captcha (đề | thông báo thành công)
- **Hoàn thành:** 31/12/2026 11:45
- **Kết quả:** `giaima_v2.0.py` — mỗi captcha thành công chỉ lưu ĐÚNG 1 ảnh
  `xacnhan_<số>_<ts>.png` (nửa trái: cổng + đề trước xử lý; nửa phải: thông báo
  thành công; nhãn + kẻ phân cách + stamp). Ảnh "trước/sau" chuyển sang chụp
  bằng `chup_bytes` giữ trong RAM (không ghi đĩa); xóa `chup`,
  `chup_man_hinh_thanh_cong`. Không còn `truocxu_ly`/`thanhcong`/
  `thanhcong_man_hinh`.
- **Nghiệm thu đã chạy thật:** `giaima.bat --headless --loai text --so-luong 1`
  (log `live_v20_1anh.log`) EXIT=0, SIM-BEB50F0D sau 4 vòng; `ket_qua/` đúng
  1 PNG mới; đọc lại ảnh ghép xác nhận bố cục + tiếng Việt + stamp đúng.

### Dựng lại hệ giải mã v2.0 sau khi site nâng cấp (bắt đề bank/c + oracle Firestore)
- **Hoàn thành:** 30/12/2026 17:47
- **Kết quả:** `giaima_v2.0.py` giải được cả 7 loại. Full chain `giaima.bat` (log `live_v20_full3.log`) **7/7 thành công, EXIT=0**: #1 text SIM-0BA591C3, #2 math SIM-F7437B24, #3 slider SIM-84F6F4D2, #4 image_grid SIM-2706DB44, #5 sequence SIM-1BF6DF0B, #6 audio SIM-70B38B96, #7 random (vẽ slider) SIM-6E45B9D7. Mỗi captcha 4 ảnh stamp (`truocxu_ly`/`thanhcong`/`thanhcong_man_hinh`/`xacnhan`). `giaima.bat` trỏ v2.0. Đã đọc lại ảnh xác nhận #5/#6/#7.
- **Fix chính trong nhiệm vụ:** solver slider (quy tắc "lỗ" piece + fallback HSV), solver sequence (prompt item chung màu #1B3A6B giữ component riêng + hoán vị + centroid/bbox + oracle), capture-gap (`fetch_direct` + adopt đề trang), phán đoán bằng `__VERIFY_LOG`.
- **Rà soát #7 theo yêu cầu người dùng:** thứ tự chụp `truocxu_ly` ĐÚNG — nửa trái là đề math 37−26=? mà tab random bốc ở vòng 1 (giải '11' khớp ảnh), nửa phải là slider vòng 2 sau khi site force-MISMATCH rotate đề (cơ chế 1–3 lần nộp đúng đầu tiên trả MISMATCH, js_captcha.js L150-156) — không phải bug. Bonus cứng hóa: chờ `__FETCH_LOG` khớp key + 250ms settle trước khi chụp (trước đó chỉ nhờ cửa sổ ổn định 1.2s tình cờ che phần render).
### Kiểm tra lại trang giả lập sau khi trang được nâng cấp
- **Hoàn thành:** 29/12/2026
- **Kết quả:** `giaima_v1.5.py --headless` THẤT BẠI ngay captcha #1 (hook im lặng, EXIT=1). `js/captcha.js` mới không còn `localStore`/đáp án phía trình duyệt: đề lấy từ `bank/c/<key>.json` (ảnh PNG/WAV, không có trường đáp án), chấm bằng Firestore Security Rules. Script cũ không còn dùng được; chưa sửa.

### Bộ ảnh Facebook tiếng Anh (thông số, model, cấu hình máy, giao diện CAPTCHA)
- **Hoàn thành:** 29/12/2026
- **Kết quả:** `anh_dang_fb/fb_en_1_stats.png`, `fb_en_2_captchas.png` (1080×1350), dựng bằng `anh_dang_fb/dung_anh_en.py`. Model "Qwen4 35B A3B (local)" do người dùng xác nhận; cấu hình đọc từ máy. Đã mở lại 2 PNG kiểm tra.

### Ảnh đăng Facebook về dự án kèm thông số tốc độ sinh
- **Hoàn thành:** 29/12/2026
- **Kết quả:** `anh_dang_fb/anh_fb_v1.0.png` (1080×1350), nguồn `anh_dang_fb/anh_fb_v1.0.html`. Số tok/s lấy từ bảng người dùng cung cấp. Đã mở lại PNG kiểm tra tiếng Việt và bố cục.

### Mặc định 1 lượt duy nhất — bấm giaima.bat giải hết 7 loại rồi kết thúc (v1.5)
- **Hoàn thành:** 29/12/2026 14:25
- **Kết quả:** `giaima_v1.5.py` — mặc định `--so-luong` = "1 lượt rồi kết thúc": bấm `giaima.bat` không tham số giải đúng 7 captcha (mỗi loại 1 lần, theo thứ tự tab) rồi tự thoát exit 0, KHÔNG chạy lặp vô hạn. Chọn loại cụ thể + không so-luong → 1 captcha. Muốn chạy tiếp: `--so-luong N` hoặc `--so-luong 0` (đến Ctrl+C). Kế thừa toàn bộ v1.4 (hook 7 loại, 4 ảnh có stamp gồm ảnh gộp). `giaima.bat` trỏ v1.5.
- **Nghiệm thu đã chạy thật:**
  - [x] `--headless` không tham số: 7/7 thành công (mỗi loại 1 lần), EXIT=0
  - [x] `--loai text` không so-luong → 1 captcha EXIT=0; `--so-luong 2 --loai math` → 2 captcha EXIT=0
  - [x] Ảnh lượt mặc định: 28 = 7×4 (truocxu_ly/thanhcong/thanhcong_man_hinh/xacnhan × 01–07)
  - [x] `giaima.bat` cmd mới (HEADED, không tham số): 7/7 thành công (SIM-6CB0D9D8 … SIM-18873E2F), EXIT=0, tiếng Việt đúng

### Ảnh xác nhận gộp: trước xử lý + thành công trong 1 bức (v1.4)
- **Hoàn thành:** 29/12/2026 14:05
- **Kết quả:** `giaima_v1.4.py` — mỗi captcha xuất thêm ảnh gộp `xacnhan_<số>_<ts>.png`: nửa TRƯỚC xử lý (cổng + mã chưa giải) cạnh nửa SAU thành công, kèm nhãn + kẻ phân cách + stamp thời gian; giữ 3 ảnh lẻ của v1.3. `giaima.bat` trỏ v1.4 (sau đó chuyển sang v1.5).
- **Nghiệm thu đã chạy thật:**
  - [x] `--headless --so-luong 2`: 2/2 thành công (SIM-8ADFB563, SIM-03B957A3), EXIT=0
  - [x] Đọc lại `xacnhan_02_20261229_140015.png`: bố cục 2 nửa + nhãn + stamp đúng

### Giải tất cả 7 loại captcha + ảnh trước khi xử lý + hiện trình duyệt (v1.3)
- **Hoàn thành:** 29/12/2026 13:56
- **Kết quả:** `giaima_v1.3.py` giải đủ 7 loại (Chữ & số, Phép tính, Ghép hình, Chọn ảnh, Thứ tự, Nghe mã, Ngẫu nhiên) bằng init script bọc `CaptchaService.fetchChallenge` đọc `{type, answer, tolerance, max_x}` từ `localStore` → tất định 100% mọi loại (kể cả audio), không cần OCR. Slider mô phỏng kéo `#sliderHandle` bằng pointer events + tinh chỉnh qua `aria-valuenow`; image_grid/sequence bấm đúng ô/nút theo đáp án. Mặc định chạy HEADED để quan sát thao tác (có `--headless`); `--loai chuoi` luân phiên 7 loại. Mỗi captcha lưu 3 ảnh có stamp: `truocxu_ly_<số>_<ts>.png` (cổng + mã TRƯỚC khi xử lý), `thanhcong_<số>_<ts>.png`, `thanhcong_man_hinh_<số>_<ts>.png`. `giaima.bat` trỏ sang v1.3.
- **Nghiệm thu đã chạy thật:**
  - [x] 7 chạy lẻ `--loai <t>` (--headless, --so-luong 1): cả 7 loại EXIT=0
  - [x] Chuỗi `--so-luong 7` (đủ 7 loại): 7/7 thành công, 7 mã SIM khác nhau, EXIT=0
  - [x] Đọc lại PNG: `truocxu_ly_03` thấy panel Ghép hình chưa xử lý + stamp 13:52:48; `thanhcong_man_hinh_05` thấy "XÁC THỰC THÀNH CÔNG" SIM-D498AA08 + stamp 13:52:58
  - [x] `giaima.bat` cmd mới (HEADED) `--so-luong 1` → EXIT=0 (SIM-234013BE), tiếng Việt đúng

### Chế độ chuỗi liên tục — giải nhiều captcha kế tiếp (v1.2)
- **Hoàn thành:** 29/12/2026 13:35
- **Kết quả:** `giaima_v1.2.py` sau mỗi lần thành công bấm `#retryBtn` (fallback reload) quay lại cổng, giải captcha kế tiếp; mỗi lần lưu 2 ảnh có stamp thời gian (`thanhcong_<số:02d>_<ts>.png`, `thanhcong_man_hinh_<số:02d>_<ts>.png`). Cờ `--so-luong N` (0 = chạy đến Ctrl+C), guard `--max-captchas 100`. `giaima.bat` trỏ sang v1.2.
- **Nghiệm thu đã chạy thật:**
  - [x] `--so-luong 3`: 3/3 thành công, exit 0, 3 mã phiên khác nhau (SIM-576E653A, SIM-AD0F1B56, SIM-5BFC0908)
  - [x] Đọc lại PNG xác nhận "XÁC THỰC THÀNH CÔNG" + stamp đúng giờ
  - [x] Chạy qua `giaima.bat` trong cmd mới: EXIT=0 (SIM-09B2A621)

### Bổ sung dấu thời gian lên hình chụp (v1.1)
- **Hoàn thành:** 29/12/2026 11:11
- **Kết quả:** `giaima_v1.1.py` đè dòng `dd/mm/yyyy HH:MM:SS` (nền đen mờ, chữ trắng, góc phải-dưới) lên cả ảnh fullpage và ảnh khung thông báo; `giaima.bat` trỏ sang v1.1.
- **Nghiệm thu:** chạy thật exit 0 (phiên `SIM-A841B869`); đọc lại PNG `thanhcong_man_hinh_20261229_111121.png` thấy rõ stamp `29/12/2026 11:11:21`.

### Tự động giải mã CAPTCHA tại https://gialapcaptcha.web.app/
- **Hoàn thành:** 29/12/2026 10:59
- **Kết quả:** `giaima.bat` mở site, trích đáp án từ node `<text>` của SVG (site chạy client mode trên `.web.app`, không cần OCR), điền + bấm xác thực, tự lặp qua các vòng force-MISMATCH ngẫu nhiên 1–3 lần của site đến khi "XÁC THỰC THÀNH CÔNG", chụp toàn màn hình + khung thông báo vào `ket_qua/`.
- **Files:** `giaima.bat` (ASCII launcher), `giaima_v1.0.py` (solver Playwright), `TASKS.md`, `ket_qua/` (ảnh chụp)
- **Nghiệm thu đã chạy thật:**
  - [x] Chạy thật: 3 vòng (2 force-MISMATCH + 1 thành công), phiên `SIM-83491ED4`, exit 0
  - [x] Đọc lại 2 PNG: thấy rõ "XÁC THỰC THÀNH CÔNG", tiếng Việt có dấu đúng
  - [x] Ca biên (a): mã đúng nhưng force-MISMATCH → nộp lại mã mới, không bỏ cuộc
  - [x] Ca biên (b): site không truy cập được → in `[X]` + exit 2, không lặp vô hạn
