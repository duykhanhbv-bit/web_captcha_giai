# -*- coding: utf-8 -*-
"""
giaima_v2.0.py — Hệ thống tự động giải mã CAPTCHA cho https://gialapcaptcha.web.app/
v2.0: DỌN SẠCH KIẾN TRÚC SAU khi site nâng cấp (js/captcha.js mới KHÔNG còn đáp án
phía trình duyệt — hook localStore của v1.0-v1.5 chết hẳn), toàn bộ hệ thống được
dựng lại:

  1. BẮT ĐỀ: trình duyệt tải đề từ bank/c/<key>.json (static, công khai). Ta gắn
     listener bắt MỌI response bank/c/*.json -> có nguyên bản đề (ảnh, toạ độ,
     shard, key...) mà không cần đụng vào code trang.
  2. GIẢI offline theo từng loại (PaddleOCR + thị giác máy tính), các quy tắc đã
     kiểm chứng bằng probe:
       - text        : PaddleOCR + sinh biến thể nhầm ký tự, độ dài = data.length.
       - math        : PaddleOCR 2x/3x + chuẩn hoá ký tự + parser recursive-descent
                       (bản sửa lỗi peek() None) + kết quả nguyên <= 6 chữ số.
       - slider      : union-stroke quanh ô trống trên bg_image -> min-x; kiểm
                       chứng qua Firestore; kéo #sliderHandle EXACT tới toạ độ đó.
       - image_grid  : silhouette + vector 24x24 + mẫu T2 (bundled grid_side.json)
                       + clustering + oracle; thiếu thì quét subset 1..4.
       - sequence    : mask theo từng màu prompt, gộp component, tâm/bbox tâm,
                       tổ hợp biến thể + oracle.
       - audio       : giải mã L_count trên sóng RMS (win 4ms/hop 2ms, cắt segment
                       bằng khoảng lặng >= 200ms),Dem số run thấp mỗi segment.
       - random      : giải theo type thật trong đề bắt được.
  3. XÁC MINH NGOÀI LỀ (ORACLE): Firestore Security Rules trả 404-không-tìm-thấy-
     document = ĐÚNG, 403-insufficient-permissions = SAI. Mỗi ứng viên được hỏi
     oracle TRƯỚC khi nộp; chỉ nộp đáp án đã xác nhận RIGHT (simulator bắt buộc
     sai 1-3 lần đầu sẽ rotate sang đề mới -> vòng lặp giải lại tự xử lý).

Mỗi captcha giải thành công lưu ĐÚNG 1 ẢNH GHÉP có stamp thời gian vào ket_qua/:
  - xacnhan_<số>_<ts>.png : nửa TRÁI = CỔNG + đề NGAY TRƯỚC khi xử lý,
                            nửa PHẢI = toàn màn hình sau khi thành công
                            (thông báo XÁC THỰC THÀNH CÔNG). Không tạo ảnh lẻ.

Cách dùng:
  python giaima_v2.0.py [--so-luong N] [--loai T] [--headless] [--max-rounds 12]
                        [--max-captchas 100] [--timeout 15] [--url URL]

  --so-luong N   Số captcha cần giải. MẶC ĐỊNH (không truyền) = 1 lượt rồi kết thúc:
                 đủ 7 loại (mỗi loại 1 lần) khi --loai chuoi, hoặc 1 captcha khi
                 chọn một loại cụ thể. 0 = chạy đến Ctrl+C (guard --max-captchas).
  --loai T       chuoi (mặc định, luân phiên 7 loại) | text | math | slider | image_grid
                 | sequence | audio | random
  --headless     Ẩn cửa sổ trình duyệt (mặc định CÓ HIỂN THỊ để quan sát thao tác).

Exit code: 0 thành công | 1 giải thất bại | 2 lỗi không mong muốn | 130 Ctrl+C.
"""
import os
import re
import sys


def setup_console_utf8():
    """Ép UTF-8 + đổi font console sang Consolas khi đang dùng font raster
    (rule toàn cục windows-terminal-utf8.md; .bat không tự đổi font được)."""
    os.environ.setdefault("PYTHONUTF8", "1")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            k32 = ctypes.windll.kernel32
            k32.SetConsoleCP(65001)
            k32.SetConsoleOutputCP(65001)
            h = k32.GetStdHandle(-11)
            mode = wintypes.DWORD()
            if k32.GetConsoleMode(h, ctypes.byref(mode)):
                k32.SetConsoleMode(h, mode.value | 0x0004)

            class COORD(ctypes.Structure):  # tự định nghĩa: wintypes.COORD không có trên Python 3.12
                _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]

            class CONSOLE_FONT_INFOEX(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wintypes.UINT),
                    ("nFont", wintypes.UINT),
                    ("dwFontSize", COORD),
                    ("FontFamily", wintypes.UINT),
                    ("FontWeight", wintypes.UINT),
                    ("FaceName", wintypes.WCHAR * 32),
                ]

            fi = CONSOLE_FONT_INFOEX()
            fi.cbSize = ctypes.sizeof(CONSOLE_FONT_INFOEX)
            if k32.GetCurrentConsoleFontEx(h, False, ctypes.byref(fi)):
                face = fi.FaceName or ""
                is_raster = not (fi.FontFamily & 0x4)  # thiếu bit TrueType
                if is_raster or face in ("Terminal", "Lucida Console"):
                    fi.FaceName = "Consolas"
                    fi.FontFamily = 54
                    fi.FontWeight = 400
                    if fi.dwFontSize.Y < 16:
                        fi.dwFontSize.Y = 16
                    k32.SetCurrentConsoleFontEx(h, False, ctypes.byref(fi))
        except Exception:
            pass
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


setup_console_utf8()

import argparse
import base64
import io
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
OUT_DIR = SCRIPT_DIR / "ket_qua"
URL_DEFAULT = "https://gialapcaptcha.web.app/"
PROJECT = "gialapcaptcha"
GRID_SIDE = SCRIPT_DIR / "grid_side.json"

# 7 loại theo thứ tự tab — dùng cho --loai chuoi; cũng chính là danh sách
# "1 lượt" mặc định (đủ 7 loại, mỗi loại 1 lần rồi kết thúc)
LOAI_CHUOI = ["text", "math", "slider", "image_grid", "sequence", "audio", "random"]
LOAI_HIEN_THI = {
    "text": "Chữ & số", "math": "Phép tính", "slider": "Ghép hình",
    "image_grid": "Chọn ảnh", "sequence": "Thứ tự", "audio": "Nghe mã", "random": "Ngẫu nhiên",
}

# ---------------------------------------------------------------------------
# Patch trang (cài qua page.add_init_script — chạy TRƯỚC mọi script của trang):
# bọc CaptchaService.fetchChallenge + verifyWithBank, ghi vào
# window.__FETCH_LOG / window.__VERIFY_LOG. Đây là NGUỒN SỰ THẬT DUY NHẤT về
# "thử thách trang đang hiển thị" (key của fetch thành công cuối cùng) và
# "kết quả xác minh" (result.ok / error_code / session_id) — thay hẳn việc
# đọc feedbackBox, vì sau rotate (loadCaptcha(true)) chữ MISMATCH cũ vẫn còn
# nguyên trên đề mới, đọc feedbackBox sẽ phán đoán sai.
# Init script chạy trước khi js/captcha.js định nghĩa window.CaptchaService,
# nên phải dùng bộ cài theo interval (chờ class xuất hiện, sống qua mọi reload).
# ---------------------------------------------------------------------------

VERIFY_PATCH_JS = """
(() => {
  const install = () => {
    try {
      const svc = window.CaptchaService;
      if (!svc || !svc.prototype) return false;
      if (svc.prototype.__PATCHED_V2) return true;

      const origFetch = svc.prototype.fetchChallenge;
      svc.prototype.fetchChallenge = async function (opts) {
        const data = await origFetch.call(this, opts);
        try {
          window.__FETCH_LOG = window.__FETCH_LOG || [];
          window.__FETCH_LOG.push({
            t: Date.now(),
            key: (data && data.key) || null,
            type: (data && data.type) || null,
          });
        } catch (_) { /* không ảnh hưởng luồng chính */ }
        return data;
      };

      const origVerify = svc.prototype.verifyWithBank;
      svc.prototype.verifyWithBank = async function (arg) {
        let res = null, err = null;
        try {
          res = await origVerify.call(this, arg);
        } catch (e) {
          err = e;
        }
        try {
          window.__VERIFY_LOG = window.__VERIFY_LOG || [];
          window.__VERIFY_LOG.push({
            t: Date.now(),
            key: (arg && arg.key) || null,
            code: (arg && arg.code) || null,
            flowId: (arg && arg.flowId) || null,
            result: err
              ? { ok: false,
                  error_code: "EXCEPTION:" + String((err && err.message) || err) }
              : (res ? { ok: !!res.ok,
                         error_code: res.error_code || null,
                         session_id: res.session_id || null } : null),
          });
        } catch (_) { /* không ảnh hưởng luồng chính */ }
        if (err) throw err;
        return res;
      };

      svc.prototype.__PATCHED_V2 = true;
      return true;
    } catch (_) {
      return false;
    }
  };
  if (install()) return;
  const iv = setInterval(() => { if (install()) clearInterval(iv); }, 50);
  setTimeout(() => clearInterval(iv), 60000);
})();
"""


def lay_ky_hien_thi(page):
    """Key thử thách trang ĐANG hiển thị = key của fetchChallenge thành công cuối
    cùng (VERIFY_PATCH_JS ghi vào __FETCH_LOG). None nếu chưa đọc được —
    dùng kiểm tra race trước khi nộp: đề phải còn là đề hiện hành."""
    try:
        return page.evaluate(
            "() => { const l = window.__FETCH_LOG || [];"
            " return l.length ? (l[l.length - 1].key || null) : null; }"
        )
    except Exception:
        return None


def cho_verify_log(page, n_truoc, timeout_s):
    """Chờ __VERIFY_LOG tăng (verifyWithBank hoàn tất — Firestore có khi mất
    12s+ trên mạng chập chờn). Trả về entry cuối cùng, hoặc None khi hết thời
    gian / trang sập (không có phản hồi xác minh)."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            n = page.evaluate("() => (window.__VERIFY_LOG || []).length")
        except Exception:
            return None
        if n > n_truoc:
            try:
                return page.evaluate(
                    "() => { const l = window.__VERIFY_LOG || [];"
                    " return l[l.length - 1] || null; }"
                )
            except Exception:
                return None
        page.wait_for_timeout(250)
    return None

# Chờ quay lại cổng (sau khi bấm #retryBtn): màn welcome đã ẩn
JS_GATE_READY = """
() => {
  const w = document.getElementById('welcomeView');
  return !w || w.classList.contains('hidden');
}
"""


# ---------------------------------------------------------------------------
# HTTP + ORACLE Firestore (xác minh đáp án ngoài trình duyệt)
# ---------------------------------------------------------------------------

def get_bytes(url, retries=5, timeout=30):
    """GET với retry + backoff (mạng tới web.app/Firestore hay chập chờn)."""
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read(), r.status
        except urllib.error.HTTPError as e:
            try:
                body = e.read()
            except Exception:
                body = b""
            return body, e.code
        except Exception as exc:
            last = exc
            if i < retries - 1:
                time.sleep(2 * (i + 1))
    raise last


def oracle(shard, key, answer, retries=3):
    """Hỏi Firestore Rules: trả 'RIGHT' (đáp án đúng), 'wrong' (sai),
    hoặc 'unknown:...' khi mạng/lỗi khác (không kết luận được).

    Bắt chước ĐÚNG YẾT firestoreAllows của trang (js/captcha.js): path gồm các
    segment qua encodeURIComponent; 404 chỉ là RIGHT khi err.status =
    "NOT_FOUND" và message chứa "/documents/v/"; 403 chỉ là wrong khi message
    chứa "insufficient permissions" (403 khác là unknown để retry).
    """
    if not shard or not key:
        return "unknown:thiếu shard/key"
    q = lambda s: urllib.parse.quote(str(s), safe="")
    path = "/".join(["v", q(shard), "c", q(key), "a", q(answer)])
    url = (f"https://firestore.googleapis.com/v1/projects/{PROJECT}/databases/(default)"
           f"/documents/{path}")
    for i in range(retries):
        body, code = get_bytes(url, retries=1, timeout=20)
        if code == 404 and b"NOT_FOUND" in body and b"/documents/v/" in body:
            return "RIGHT"
        # Giống hệt firestoreAllows của trang: CHỈ 403 kèm "insufficient
        # permissions" mới là đáp án sai; 403 khác (rate-limit/quota) là
        # unknown để retry, tránh kết luận oan cho ứng viên đúng.
        if code == 403 and b"insufficient permissions" in body:
            return "wrong"
        if code in (403, 429) or code >= 500:
            if i < retries - 1:
                time.sleep(1.5 * (i + 1))
                continue
        if i < retries - 1:
            time.sleep(1.5 * (i + 1))
    return f"unknown:code={code}"


def oracle_pick(shard, key, cands, cap=60):
    """Hỏi oracle từng ứng viên theo thứ tự; trả ứng viên RIGHT đầu tiên.

    Chỉ ứng viên đã xác nhận RIGHT mới được nộp (simulator bắt buộc sai
    1-3 lần sẽ rotate đề mới — vòng lặp ngoài xử lý việc đó).
    """
    n = 0
    for c in cands:
        if n >= cap:
            break
        n += 1
        r = oracle(shard, key, c)
        if r == "RIGHT":
            return c
        if r.startswith("unknown"):
            print(f"    [!] oracle không kết luận được về '{c}' ({r}) — bỏ qua")
    return None


# ---------------------------------------------------------------------------
# Helpers giải: data-URI -> PIL/cv2, PaddleOCR lazy-init
# ---------------------------------------------------------------------------

_OCR = None


def get_ocr():
    """Nạp PaddleOCR một lần (mô hình đã cache trong ~/.paddlex).

    TẮT 3 module pipeline mặc định của PaddleOCR 3.x (doc-orientation,
    unwarping, textline-orientation) — chúng làm hỏng ảnh captcha chữ nhỏ
    và gây đọc thiếu ký tự (đã kiểm chứng: '7CMK25' conf 1.0 khi tắt).
    """
    global _OCR
    if _OCR is None:
        import logging
        os.environ["FLAGS_use_mkldnn"] = "0"
        os.environ["GLOG_minloglevel"] = "2"
        logging.getLogger("ppocr").setLevel(logging.ERROR)
        from paddleocr import PaddleOCR
        try:
            _OCR = PaddleOCR(lang="en", enable_mkldnn=False,
                             use_doc_orientation_classify=False,
                             use_doc_unwarping=False,
                             use_textline_orientation=False)
        except TypeError:
            try:
                _OCR = PaddleOCR(lang="en", enable_mkldnn=False)
            except TypeError:
                _OCR = PaddleOCR(lang="en")
    return _OCR


def data_uri_bytes(s):
    """'data:...;base64,xxx' -> nguyên bytes."""
    return base64.b64decode(s.split(",", 1)[1])


def uri_to_pil(s):
    from PIL import Image
    return Image.open(io.BytesIO(data_uri_bytes(s))).convert("RGB")


def uri_to_cv(s):
    import numpy as np
    import cv2
    buf = np.frombuffer(data_uri_bytes(s), np.uint8)
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)


_OCR_TMP = SCRIPT_DIR / "_ocr_tmp.png"


def ocr_concat(pil_img, scales=(1, 2)):
    """OCR ở nhiều tỉ lệ; trả [(chuỗi_gộp, conf_cao_nhất)] theo từng scale."""
    from PIL import Image
    ocr = get_ocr()
    out = []
    for sc in scales:
        im = pil_img if sc == 1 else pil_img.resize(
            (pil_img.width * sc, pil_img.height * sc), Image.LANCZOS)
        im.save(_OCR_TMP)
        texts, scores = [], []
        try:
            for r in ocr.predict(str(_OCR_TMP)):
                texts.extend(r["rec_texts"])
                scores.extend(r["rec_scores"])
        except Exception as exc:
            print(f"    [!] OCR lỗi ở scale x{sc}: {exc}")
        out.append(("".join(texts), max(scores) if scores else 0.0))
    return out


# ---------------------------------------------------------------------------
# Solver TEXT — PaddleOCR + biến thể nhầm ký tự (độ dài = data.length)
# ---------------------------------------------------------------------------

# Chữ in hoa/text captcha chỉ gồm A-Z0-9; map nhầm lẫn thường gặp của OCR
CONF_TEXT = {
    "0": ["O", "Q", "D"], "O": ["0", "Q", "D"], "Q": ["O", "0"], "D": ["O", "0"],
    "1": ["I", "L", "T"], "I": ["1", "L", "T"], "L": ["1", "I"], "T": ["1", "I", "L"],
    "5": ["S"], "S": ["5"], "8": ["B"], "B": ["8"], "2": ["Z"], "Z": ["2"],
    "6": ["G"], "G": ["6"], "9": ["G"], "U": ["V"], "V": ["U", "W"], "W": ["V"],
    "E": ["F"], "F": ["E"],
}


def solve_text(ch):
    """Trả danh sách ứng viên (đã UPPER — trang mặc định case-insensitive).

    OCR có thể đọc thiếu ký tự nên KHÔNG lọc cứng theo length ở đây; sinh thêm
    ứng viên bằng chèn ký tự vào base, rồi để oracle Firestore quyết định.
    """
    import itertools
    img = uri_to_pil(ch["image"])
    length = int(ch.get("length") or 0)
    bases = []
    for text, _conf in ocr_concat(img, scales=(1, 2, 3)):
        t = re.sub(r"[^A-Z0-9]", "", text.upper())
        if t and t not in bases:
            bases.append(t)
    cands, seen = [], set()

    def add(s):
        if s and s not in seen:
            seen.add(s)
            cands.append(s)

    for t in bases:
        add(t)
        amb = [i for i, c in enumerate(t) if CONF_TEXT.get(c)]
        for i in amb:
            for a in CONF_TEXT[t[i]]:
                add(t[:i] + a + t[i + 1:])
        if len(cands) <= 300:
            for i, j in itertools.combinations(amb, 2):
                for a in CONF_TEXT[t[i]]:
                    for b in CONF_TEXT[t[j]]:
                        add(t[:i] + a + t[i + 1:j] + b + t[j + 1:])
        # chèn 1 ký tự (OCR đọc thiếu): ưu tiên đúng length nếu biết
        if length and len(t) < length:
            for pos in range(len(t) + 1):
                for c in "0O1IL5S8B2Z6G9UVWEF":
                    add(t[:pos] + c + t[pos:])
    # ưu tiên ứng viên ĐÚNG độ dài trước (oracle chỉ hỏi tối đa 60 ứng viên)
    if length:
        cands.sort(key=lambda s: 0 if len(s) == length else 1)
    return cands[:400]


# ---------------------------------------------------------------------------
# Solver MATH — OCR 2x/3x + chuẩn hoá + parser recursive-descent (đã sửa)
# ---------------------------------------------------------------------------

MATH_OPS = {"+": "+", "-": "-", "*": "*", "/": "/", "x": "*", "X": "*", "×": "*",
            "÷": "/", "−": "-", "–": "-", "—": "-"}
MATH_FIX = {"l": "1", "I": "1", "|": "1", "O": "0", "o": "0", "D": "0", "S": "5",
            "B": "8", "Z": "2", "z": "2", "s": "5", "g": "9", "q": "9", "T": "7"}


def norm_expr(s):
    s = re.sub(r"\s+", "", s.strip())
    out = []
    for ch in s:
        if ch in MATH_OPS:
            out.append(MATH_OPS[ch])
        elif ch.isdigit():
            out.append(ch)
        elif ch in MATH_FIX:
            out.append(MATH_FIX[ch])
        elif ch in "().":
            out.append(ch)
        # ký tự khác (=, ?...) bị bỏ
    return "".join(out)


def parse_expr(s):
    """expr = term (('+'|'-') term)*; term = factor (('*'|'/') factor)*;
    factor = ('-')? primary; primary = number | '(' expr ')'."""
    pos = 0

    def peek():
        return s[pos] if pos < len(s) else None

    def expr():
        nonlocal pos
        v = term()
        # QUAN TRỌNG: peek() trả None khi hết chuỗi; '' in '+-' là True nên
        # phải chặn rõ None (l bug gốc của probe36)
        while peek() is not None and peek() in "+-":
            op = s[pos]
            pos += 1
            v2 = term()
            v = v + v2 if op == "+" else v - v2
        return v

    def term():
        nonlocal pos
        v = factor()
        while peek() is not None and peek() in "*/":
            op = s[pos]
            pos += 1
            v2 = factor()
            if op == "*":
                v = v * v2
            else:
                if v2 == 0:
                    return None
                v = v / v2
        return v

    def factor():
        nonlocal pos
        if peek() == "-":
            pos += 1
            return -factor()
        if peek() == "+":
            pos += 1
            return factor()
        return primary()

    def primary():
        nonlocal pos
        if peek() == "(":
            pos += 1
            v = expr()
            if peek() == ")":
                pos += 1
            return v
        m = re.match(r"\d+(?:\.\d+)?", s[pos:])
        if not m:
            return None
        pos += len(m.group())
        return float(m.group())

    try:
        v = expr()
        if pos != len(s):
            return None
        return v
    except Exception:
        return None


def fmt_val(v):
    if v is None:
        return None
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return str(v)


def solve_math(ch):
    """OCR biểu thức -> parse -> kết quả nguyên <= 6 chữ số."""
    img = uri_to_pil(ch["image"])
    cands, seen = [], set()
    for text, _conf in ocr_concat(img, scales=(2, 3)):
        e = norm_expr(text)
        if not e:
            continue
        fv = fmt_val(parse_expr(e))
        if fv and fv.lstrip("-").isdigit() and len(fv.lstrip("-")) <= 6 and fv not in seen:
            seen.add(fv)
            cands.append(fv)
    return cands


# ---------------------------------------------------------------------------
# Solver SLIDER — union-stroke quanh ô trống trên bg_image -> min-x
# ---------------------------------------------------------------------------

def _slider_hole_minx(img):
    """(min-x "lỗ" = vùng trong piece, bán kính dilate đã dùng) hoặc (None, None).

    Piece = hình cắt ghép viền trắng + lõi màu; viền trắng có thể hở vài px
    (anti-alias) khiến flood-fill tràn vào trong. Dilate white rồi flood-fill
    từ biên: vùng non-white lớn nhất không thông biên = lõi piece.
    Lặp bán kính 2->3->4 đến khi thấy lỗ (>=150px) để chịu hở viền rộng hơn.
    """
    import numpy as np
    import cv2
    white = np.all(img > 235, axis=2).astype(np.uint8)
    for r in (2, 3, 4):
        white_d = cv2.dilate(white, np.ones((2 * r + 1, 2 * r + 1), np.uint8),
                             iterations=1)
        ff = (~white_d).astype(np.uint8)
        h, w = ff.shape
        mask = np.zeros((h + 2, w + 2), np.uint8)
        cv2.floodFill(ff, mask, (0, 0), 2)
        holes = (ff == 1).astype(np.uint8)
        nlab, _lab, stats, _cent = cv2.connectedComponentsWithStats(holes, 8)
        best, best_a = None, 0
        for i in range(1, nlab):
            a = int(stats[i][4])
            if a >= 150 and a > best_a:
                best, best_a = stats[i], a
        if best is not None:
            return int(best[0]), r
    return None, None


def _slider_fill_minx(img):
    """Min-x lõi piece = vùng màu xám/slate (S thấp, V trung bình) lớn nhất."""
    import numpy as np
    import cv2
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    s, v = hsv[:, :, 1], hsv[:, :, 2]
    # xám/slate: bão hòa thấp, không quá sáng (cloud/trời); đồi xanh loại trừ
    # bởi chiều rộng component (ngăn qua full ảnh), cây/trunk loại trừ bởi S cao
    fill = ((s < 110) & (v >= 60) & (v <= 220)).astype(np.uint8)
    fill = cv2.morphologyEx(fill, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    nlab, _lab, stats, _cent = cv2.connectedComponentsWithStats(fill, 8)
    best, best_a = None, 0
    for i in range(1, nlab):
        x, y, w, h, a = (int(stats[i][0]), int(stats[i][1]), int(stats[i][2]),
                         int(stats[i][3]), int(stats[i][4]))
        if a < 150 or not (25 <= w <= 120 and 20 <= h <= 130):
            continue
        if a > best_a:
            best, best_a = (x, w, h, a), a
    if best is None:
        return None
    return best[0]


def _slider_ring_minx(img):
    """Min-x vòng viền trắng (fallback): component trắng mỏng, bbox vừa piece."""
    import numpy as np
    import cv2
    white = np.all(img > 235, axis=2).astype(np.uint8)
    nlab, _lab, stats, _cent = cv2.connectedComponentsWithStats(white, 8)
    main = None
    for i in range(1, nlab):
        x, y, w, h, a = (int(stats[i][0]), int(stats[i][1]), int(stats[i][2]),
                         int(stats[i][3]), int(stats[i][4]))
        if a < 8 or not (40 <= w <= 90 and 26 <= h <= 115):
            continue
        if a / float(w * h) < 0.5:
            if main is None or a > main[1]:
                main = (x, a)
    if main is None:
        return None
    return main[0]


def solve_slider(ch):
    """Đáp án slider = mép trái piece (viền trắng). Quy tắc: lõi piece = vùng
    non-white kín lớn nhất (lỗ sau dilate bán kính r), đáp án = hole_min - r - 2;
    fallback: lõi HSV, rồi vòng viền trắng. Trả danh sách ứng viên ±cửa sổ."""
    import numpy as np
    img = uri_to_cv(ch["bg_image"])
    max_x = int(ch.get("max_x") or 268)
    anchors = []
    hx, hr = _slider_hole_minx(img)
    if hx is not None:
        # đáp án = mép trái viền = lõi − 2; lõi = hole − hr => đáp án = hx − hr − 2
        anchors += [hx + d for d in range(-(hr + 4), 2)]
    fx = _slider_fill_minx(img)
    if fx is not None:
        anchors += [fx + d for d in (-3, -2, -1, 0, 1, 2)]
    rx = _slider_ring_minx(img)
    if rx is not None:
        anchors += [rx + d for d in (-1, 0, 1)]
    cands = []
    for xv in anchors:
        if 0 <= xv <= max_x:
            s = str(int(xv))
            if s not in cands:
                cands.append(s)
    return cands


# ---------------------------------------------------------------------------
# Solver IMAGE_GRID — silhouette + vector 24x24 + mẫu T2 bundled + clustering
# ---------------------------------------------------------------------------

_T2_CACHE = None


def load_t2():
    """Nạp vector T2 (mẫu chuẩn 6 nhãn) từ grid_side.json đi kèm; L2-normalize."""
    global _T2_CACHE
    if _T2_CACHE is None:
        import numpy as np
        data = json.loads(GRID_SIDE.read_text(encoding="utf-8"))
        t2 = {}
        for name, vec in data["t2"].items():
            v = np.array(vec, dtype=np.float32)
            t2[name] = v / max(float(np.linalg.norm(v)), 1e-9)
        _T2_CACHE = t2
    return _T2_CACHE


def silhouette_clean(pil_img, min_area=100, med=5):
    """Nền = màu.mode; mask dist>12 (int32 TRƯỚC khi bình phương — int16 tràn);
    median_filter 5; giữ component >= min_area; crop bbox."""
    import numpy as np
    from collections import Counter
    from scipy import ndimage
    a = np.array(pil_img.convert("RGB")).astype(np.int32)
    flat = a.reshape(-1, 3)
    cnt = Counter(map(tuple, flat))
    bg = np.array(cnt.most_common(1)[0][0], dtype=np.int32)
    dist = np.sqrt(((a - bg) ** 2).sum(axis=2))
    mask = (dist > 12).astype(np.uint8)
    mask = ndimage.median_filter(mask, size=med)
    lab, n = ndimage.label(mask, structure=np.ones((3, 3)))
    if n == 0:
        return None
    sizes = ndimage.sum(mask, lab, range(1, n + 1))
    keep = np.isin(lab, np.where(sizes >= min_area)[0] + 1)
    if not keep.any():
        return None
    rows = np.any(keep, axis=1)
    cols = np.any(keep, axis=0)
    r0, r1 = np.where(rows)[0][[0, -1]]
    c0, c1 = np.where(cols)[0][[0, -1]]
    return keep[r0:r1 + 1, c0:c1 + 1]


def to_vec(sub, size=24):
    import numpy as np
    from PIL import Image
    im = Image.fromarray((sub * 255).astype(np.uint8)).resize((size, size), Image.NEAREST)
    return (np.array(im) > 128).astype(np.float32).flatten()


def cluster_vecs(V, thr):
    """Single-linkage clustering theo cos-sim >= thr (union-find)."""
    import numpy as np
    n = len(V)
    S = np.clip(V @ V.T, -1, 1)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(n):
        for j in range(i + 1, n):
            if S[i, j] >= thr:
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[ri] = rj
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    return [sorted(c) for c in groups.values()]


def solve_image_grid(ch):
    """Ensemble ứng viên (T2 + cluster + union) rồi quét subset 1..4 nếu cần.

    Trả list chuỗi 'id,id,...' (id ô đã verify RIGHT hoặc None nếu mọi cách đều
    trượt — vòng ngoài sẽ rotate đề mới).
    """
    import itertools
    import numpy as np
    tiles = ch.get("tiles") or []
    target = ch.get("target_id")
    shard, key = ch.get("shard"), ch.get("key")
    if not tiles or not target:
        return []
    vecs = []
    for t in tiles:
        sub = silhouette_clean(uri_to_pil(t["image"]))
        if sub is None:
            return []
        v = to_vec(sub)
        vecs.append(v / max(float(np.linalg.norm(v)), 1e-9))
    Vn = np.array(vecs)
    T2 = load_t2()
    names = sorted(T2)
    n = len(vecs)

    cands, seen = [], set()

    def add(ids):
        ct = tuple(sorted(ids))
        if ct and ct not in seen:
            seen.add(ct)
            cands.append(ct)

    # view 1: nhãn argmax T2 == target
    t2set = []
    for i in range(n):
        sims = {nm: float(Vn[i] @ T2[nm]) for nm in names}
        if max(sims, key=sims.get) == target:
            t2set.append(i)
    if t2set:
        add(t2set)
    # view 2: clustering 3 ngưỡng
    for thr in (0.88, 0.85, 0.90):
        for c in cluster_vecs(Vn, thr):
            add(c)
    # view 3: union t2set với từng cluster
    for thr in (0.88, 0.85):
        for c in cluster_vecs(Vn, thr):
            add(set(t2set) | set(c))
    # view 4: union cặp cluster gần giống nhau (mean cos > 0.85)
    cls88 = cluster_vecs(Vn, 0.88)
    for a, b in itertools.combinations(range(len(cls88)), 2):
        ma = Vn[cls88[a]].mean(axis=0)
        mb = Vn[cls88[b]].mean(axis=0)
        ma = ma / max(float(np.linalg.norm(ma)), 1e-9)
        mb = mb / max(float(np.linalg.norm(mb)), 1e-9)
        if float(ma @ mb) > 0.85:
            add(cls88[a] + cls88[b])
    cands.sort(key=lambda c: -len(c))

    picked = oracle_pick(shard, key, [",".join(str(i) for i in c) for c in cands], cap=40)
    if picked:
        return [picked]

    # fallback: quét subset 1..4 qua oracle (tối đa C(n,1..4) truy vấn, chặn 255)
    print("    [!] ensemble trượt — quét subset 1..4 qua oracle...")
    q = 0
    for size in range(1, min(4, n) + 1):
        for combo in itertools.combinations(range(n), size):
            if q >= 255:
                break
            q += 1
            ans = ",".join(str(i) for i in combo)
            r = oracle(shard, key, ans)
            if r == "RIGHT":
                return [ans]
            if r.startswith("unknown"):
                time.sleep(0.3)
    return []


# ---------------------------------------------------------------------------
# Solver SEQUENCE — mask theo màu prompt + biến thể centroid/bbox + oracle
# ---------------------------------------------------------------------------

def seq_color_components(img, items, tol):
    """dict màu prompt -> list component >= 25px, mỗi component 2 điểm:
    'cent' (centroid) và 'bc' (tâm bbox). Dedup theo centroid.

    Probe cc6f: tolerance chấp nhận centroid 1 chữ số (RIGHT đầu tiên).
    """
    import numpy as np
    import cv2
    groups = {}
    for it in items:
        color = it["color"].upper()
        if color in groups:
            continue
        c = color.lstrip("#")
        r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
        m = ((np.abs(img[:, :, 2].astype(int) - r) < tol) &
             (np.abs(img[:, :, 1].astype(int) - g) < tol) &
             (np.abs(img[:, :, 0].astype(int) - b) < tol)).astype(np.uint8)
        nlab, _lab, stats, cent = cv2.connectedComponentsWithStats(m, 8)
        comps, seen = [], set()
        for j in range(1, nlab):
            if stats[j][4] < 25:
                continue
            cpt = (round(float(cent[j][0]), 1), round(float(cent[j][1]), 1))
            if cpt in seen:
                continue
            seen.add(cpt)
            x, y, w, h = stats[j][:4]
            comps.append({"cent": cpt,
                          "bc": (round(x + w / 2.0, 1), round(y + h / 2.0, 1))})
        groups[color] = comps
    return groups


def solve_sequence(ch):
    """Trả chuỗi 'x.y:x.y,...' đã verify RIGHT, hoặc [] (vòng ngoài rotate đề).

    Đáp án = điểm click theo THỨ TỰ prompt item. Nhiều prompt item dùng chung
    màu (vd ✚ và ♥ cùng #1B3A6B) thì mỗi item phải nhận MỘT component khác
    nhau của nhóm màu đó — sinh hoán vị riêng biệt rồi hỏi oracle.
    """
    import itertools
    img = uri_to_cv(ch["image"])
    items = ch.get("prompt_items") or []
    shard, key = ch.get("shard"), ch.get("key")
    if not items or not shard or not key:
        return []
    groups = None
    for tol in (18, 22):  # tol >= 25 sẽ gộp nhầm #1B3A6B với #2C3E50
        groups = seq_color_components(img, items, tol)
        if all(groups.get(it["color"].upper()) for it in items):
            break
    if any(not groups.get(it["color"].upper()) for it in items):
        print("    [!] thiếu màu trên canvas — bỏ đề này")
        return []
    # gộp prompt item theo màu; mỗi nhóm màu -> các tuple chỉ số component
    # khác nhau (thứ tự = thứ tự prompt item trong nhóm)
    by_color = {}
    for idx, it in enumerate(items):
        by_color.setdefault(it["color"].upper(), []).append(idx)
    per_color = []
    for color, idxs in by_color.items():
        tuples = list(itertools.permutations(range(len(groups[color])), len(idxs)))
        per_color.append((idxs, tuples))
    pool = []
    for assigns in itertools.product(*[ts for _, ts in per_color]):
        pos = {}
        for (idxs, _), ca in zip(per_color, assigns):
            for idx, ci in zip(idxs, ca):
                pos[idx] = ci
        for var in ("cent", "bc"):
            ans = ",".join(
                f"{x:.1f}:{y:.1f}" for x, y in
                (groups[items[i]["color"].upper()][pos[i]][var]
                 for i in range(len(items))))
            pool.append(ans)
    if len(pool) > 255:
        print(f"    [!] {len(pool)} tổ hợp — cắt còn 255")
        pool = pool[:255]
    print(f"    [i] sequence: {len(pool)} tổ hợp ứng viên")
    picked = oracle_pick(shard, key, pool, cap=len(pool))
    return [picked] if picked else []


# ---------------------------------------------------------------------------
# Solver AUDIO — quy tắc L_count (RMS envelope, đã kiểm chứng 27/27)
# ---------------------------------------------------------------------------

def load_wav_bytes(data_uri):
    """data:audio/wav;base64 -> (mảng float32 [-1..1], sample_rate)."""
    import wave
    import numpy as np
    data = base64.b64decode(data_uri.split(",", 1)[1])
    with wave.open(io.BytesIO(data), "rb") as w:
        sr, n, ch = w.getframerate(), w.getnframes(), w.getnchannels()
        raw = w.readframes(n)
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch == 2:
        x = x.reshape(-1, 2).mean(axis=1)
    return x, sr


def decode_Lcount(x, sr):
    """Envelope RMS win=4ms/hop=2ms -> ngưỡng (p5+p95)/2 -> RLE -> cắt tại
    run HIGH >= 200ms -> mỗi segment đếm số run LOW = 1 chữ số."""
    import numpy as np
    win = int(0.004 * sr)
    hop = int(0.002 * sr)
    env = np.array([np.sqrt((x[i:i + win] ** 2).mean())
                    for i in range(0, len(x) - win, hop)])
    if len(env) == 0:
        return [], 0
    thr = (np.percentile(env, 5) + np.percentile(env, 95)) / 2.0
    state = env > thr
    rle = []
    cur, cnt = bool(state[0]), 1
    for s in state[1:]:
        if s == cur:
            cnt += 1
        else:
            rle.append((cur, cnt))
            cur, cnt = bool(s), 1
    rle.append((cur, cnt))
    sep = int(200.0 / (hop / sr * 1000))  # số hop tương ứng 200ms
    segs, curseg = [], []
    for s, c in rle:
        if s and c >= sep:
            segs.append(curseg)
            curseg = []
        else:
            curseg.append((s, c))
    segs.append(curseg)
    segs = [sg for sg in segs if sg]
    digits = [sum(1 for s, _c in sg if not s) for sg in segs]
    return digits, len(segs)


def solve_audio(ch):
    """Giải mã âm thanh -> chuỗi chữ số; chỉ tin khi số segment == length."""
    x, sr = load_wav_bytes(ch["audio"])
    digits, nseg = decode_Lcount(x, sr)
    length = int(ch.get("length") or 0)
    if not digits:
        return []
    code = "".join(str(min(d, 9)) for d in digits)
    if length and nseg != length:
        print(f"    [!] nseg={nseg} != length={length} — vẫn thử '{code}'")
    return [code]


# ---------------------------------------------------------------------------
# Bắt đề: listener mọi response bank/c/<key>.json (đề công khai, không cần hook)
# ---------------------------------------------------------------------------

class BankCapture:
    """Gom các thử thách trang tải về, theo thứ tự bắt được."""

    BANK_RE = re.compile(r"/bank/c/([0-9a-zA-Z]+)\.json(?:\?|$)")

    def __init__(self):
        self.order = []   # key theo thứ tự xuất hiện
        self.items = {}   # key -> dict đề nguyên bản
        self.last_ts = 0.0  # thời điểm bắt capture mới nhất (time.time())
        self.page = None    # trang đang theo dõi (để pump sự kiện khi chờ)

    def attach(self, page):
        self.page = page

        def on_response(resp):
            m = self.BANK_RE.search(resp.url or "")
            if not m:
                return
            try:
                d = resp.json()
            except Exception:
                return
            if isinstance(d, dict) and d.get("key"):
                k = str(d["key"])
                if k not in self.items:
                    self.order.append(k)
                self.items[k] = d
                self.last_ts = time.time()

        page.on("response", on_response)

    def latest(self):
        return self.order[-1] if self.order else None

    def fetch_direct(self, key):
        """GET thẳng bank/c/<key>.json — phao cứu sinh khi response listener bỏ
        lỡ một phản hồi. Nguyên nhân đã ghi nhận: fetch của site KHÔNG
        cache-busting nên key quay lại trong pool sẽ trùng HTTP cache của
        Chromium (response event có thể không tới handler); ngoài ra vòng chờ
        thuần time.sleep không pump sự kiện Playwright nên capture dồn ứ.
        File tĩnh công khai — site fetch đúng file này, nội dung không qua
        transformation. Nạp vào items để các luồng khác dùng lại được."""
        url = URL_DEFAULT.rstrip("/") + "/bank/c/" + str(key) + ".json"
        try:
            body, code = get_bytes(url, retries=2, timeout=15)
            if code != 200:
                return None
            d = json.loads(body.decode("utf-8"))
        except Exception:
            return None
        if not isinstance(d, dict) or str(d.get("key") or "") != str(key):
            return None
        k = str(key)
        if k not in self.items:
            self.order.append(k)
        self.items[k] = d
        self.last_ts = time.time()
        return d

    def wait_latest_stable(self, prev_key, timeout_s, expect_type=None,
                           stable_s=1.2):
        """Chờ đề MOI NHẤT ổn định: key khác prev_key, đúng loại nếu expect_type,
        và không có capture nào mới hơn trong stable_s giây gần nhất.

        Vì sao cần "ổn định": refreshBtn/lỗi mạng có thể khiến một fetch treo
        resolve MUỘN rồi ghi đè currentKey bằng đề khác (đã ghi nhận trong
        probe) — chờ ~1.2s không có capture mới bảo đảm đề về đích, tránh
        giải đề sắp bị thay thế.
        """
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            if time.time() - self.last_ts >= stable_s:
                # đề mới nhất không còn bị "tràn" bởi capture mới — xét duyệt
                for k in reversed(self.order):
                    if k == prev_key:
                        continue
                    item = self.items.get(k)
                    if not item:
                        continue
                    if expect_type is None or item.get("type") == expect_type:
                        return k, item
            # PHẢI pump qua Playwright: time.sleep thuần không dispatch các sự
            # kiện response dồn đợi trong hàng đợi -> handler chạy muộn, hàm
            # này trả về đề CŨ đã capture từ trước trong khi trang đã đổi đề.
            # wait_for_timeout vừa chờ vừa pump; page sập thì dừng sạch.
            if self.page is not None:
                try:
                    self.page.wait_for_timeout(150)
                except Exception:
                    return None, None
            else:
                time.sleep(0.15)
        return None, None


# ---------------------------------------------------------------------------
# Ảnh có stamp thời gian (giữ nguyên từ v1.x)
# ---------------------------------------------------------------------------

def stamp_image(path, text):
    """Đè dòng chữ thời gian lên góc phải-dưới ảnh: nền đen mờ, chữ trắng."""
    from PIL import Image, ImageDraw, ImageFont

    img = Image.open(path).convert("RGBA")
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font = None
    for font_path in (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\calibri.ttf"):
        try:
            font = ImageFont.truetype(font_path, max(16, img.width // 45))
            break
        except OSError:
            continue
    if font is None:
        font = ImageFont.load_default()
    l, t, r, b = draw.textbbox((0, 0), text, font=font)
    tw, th = r - l, b - t
    pad = max(8, img.width // 100)
    x1 = img.width - tw - pad * 2
    y1 = img.height - th - pad * 2
    box = [x1, y1, x1 + tw + pad * 2, y1 + th + pad * 2]
    if hasattr(draw, "rounded_rectangle"):
        draw.rounded_rectangle(box, radius=pad, fill=(0, 0, 0, 140))
    else:
        draw.rectangle(box, fill=(0, 0, 0, 140))
    draw.text((x1 + pad - l, y1 + pad - t), text, font=font, fill=(255, 255, 255, 255))
    Image.alpha_composite(img, overlay).save(path)


def chup_bytes(page):
    """Chụp toàn trang trả về PNG bytes — KHÔNG ghi ra đĩa. Chỉ dùng để ghép
    ảnh xác nhận cuối cùng; stamp thời gian đè lên ảnh gộp trong
    ghep_anh_xac_nhan nên từng nửa không cần stamp riêng."""
    return page.screenshot(full_page=True)


def ve_nhan(draw, font, cx, cy, text, fill):
    """Vẽ chữ căn giữa tại (cx, cy) — không phụ thuộc anchor của PIL default font."""
    l, t, r, b = draw.textbbox((0, 0), text, font=font)
    draw.text((cx - (r - l) / 2 - l, cy - (b - t) / 2 - t), text, font=font, fill=fill)


def ghep_anh_xac_nhan(src_truoc, src_sau, path_out):
    """Ghép 2 màn hình (trước xử lý | thành công) vào 1 bức ảnh duy nhất.
    src_truoc/src_sau nhận PNG bytes (mặc định — không ghi ảnh lẻ ra đĩa)
    hoặc đường dẫn file."""
    import io
    from PIL import Image, ImageDraw, ImageFont

    def ve_font(size):
        for font_path in (r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\arial.ttf",
                          r"C:\Windows\Fonts\calibri.ttf"):
            try:
                return ImageFont.truetype(font_path, size)
            except OSError:
                continue
        return ImageFont.load_default()

    def scale_h(img, h):
        w = max(1, int(img.width * h / img.height))
        return img.resize((w, h), Image.LANCZOS)

    def mo(src):
        if isinstance(src, (bytes, bytearray)):
            return Image.open(io.BytesIO(src)).convert("RGBA")
        return Image.open(src).convert("RGBA")

    OUT_DIR.mkdir(exist_ok=True)
    a = mo(src_truoc)
    b = mo(src_sau)
    H = 900
    a = scale_h(a, H)
    b = scale_h(b, H)
    gap, header, margin = 32, 64, 24
    W = margin * 2 + a.width + gap + b.width
    canvas = Image.new("RGBA", (W, header + H + margin), (243, 244, 246, 255))
    canvas.paste(a, (margin, header), a)
    canvas.paste(b, (margin + a.width + gap, header), b)
    draw = ImageDraw.Draw(canvas)
    font = ve_font(26)
    ve_nhan(draw, font, margin + a.width // 2, header // 2,
            "TRƯỚC KHI XỬ LÝ", (180, 30, 30, 255))
    ve_nhan(draw, font, margin + a.width + gap + b.width // 2, header // 2,
            "SAU KHI THÀNH CÔNG", (20, 110, 50, 255))
    draw.line([(margin + a.width + gap // 2, 8),
               (margin + a.width + gap // 2, header + H + margin - 8)],
              fill=(120, 120, 120, 255), width=2)
    canvas.save(path_out)
    stamp_image(path_out, datetime.now().strftime("%d/%m/%Y %H:%M:%S"))
    return path_out


# ---------------------------------------------------------------------------
# Thao tác quan sát được trên trình duyệt
# ---------------------------------------------------------------------------

def go_may(page, selector, value):
    """Bấm vào ô nhập, xóa trắng rồi gõ từng ký tự (nhìn thấy thao tác điền)."""
    inp = page.locator(selector)
    inp.click()
    inp.fill("")
    page.keyboard.type(str(value), delay=70)
    page.wait_for_timeout(250)


def bam_tab(page, loai):
    """Bấm tab loại captcha trên cổng (kích hoạt loadCaptcha cho loại đó)."""
    page.locator(f'.type-tab[data-type="{loai}"]').click()
    page.wait_for_timeout(300)


def keo_slider_exact(page, target, max_x):
    """Kéo #sliderHandle để aria-valuenow ĐÚNG BẰNG target (Firestore chấm chính xác).

    Site quy đổi: delta_val = (delta_px / trackUsable) * max_x; mỗi lần kéo đọc
    lại aria-valuenow và tinh chỉnh, tối đa 6 lần.
    """
    for _ in range(6):
        info = page.evaluate("""() => {
            const t = document.getElementById('sliderTrack');
            const h = document.getElementById('sliderHandle');
            const b = h.getBoundingClientRect();
            return {
              // GIỐNG HẲN công thức quy đổi của site: moveDrag tính
              // trackUsable = track.clientWidth - handle.offsetWidth - 4
              // (js_app.js). OffsetWidth của track có thể cộng thêm padding/border
              // => kéo lệch; vòng tinh chỉnh bên dưới tự sửa nhưng nên khớp ngay.
              usable: Math.max(1, t.clientWidth - h.offsetWidth - 4),
              cx: b.x + b.width / 2, cy: b.y + b.height / 2,
              cur: Number(h.getAttribute('aria-valuenow')) || 0,
            };
        }""")
        delta = target - info["cur"]
        if delta == 0:
            break
        dx = delta / max(1, max_x) * info["usable"]
        page.mouse.move(info["cx"], info["cy"])
        page.mouse.down()
        steps = max(6, min(40, int(abs(dx) / 6)))
        for i in range(1, steps + 1):
            page.mouse.move(info["cx"] + dx * i / steps, info["cy"])
            page.wait_for_timeout(12)
        page.mouse.up()
        page.wait_for_timeout(150)

    cur = page.evaluate(
        "() => Number(document.getElementById('sliderHandle').getAttribute('aria-valuenow')) || 0"
    )
    return cur == target, cur


def chon_anh(page, ids):
    """Bấm các ô .grid-tile theo danh sách id (mỗi ô bấm 1 lần = chọn)."""
    tiles = page.locator("#imageGrid .grid-tile")
    for i in ids:
        tiles.nth(int(i)).click()
        page.wait_for_timeout(180)
    return len(page.locator("#imageGrid .grid-tile.selected").all())


def dem_badge_sequence(page):
    return page.evaluate(
        "() => document.querySelectorAll('#sequenceCanvas .seq-order-badge').length")


def bam_thu_tu(page, answer, count, img_w, img_h):
    """Bấm lên #sequenceCanvas tại toạ độ đã giải (đơn vị 320x150 quy về client).

    Badge .seq-order-badge phủ lên điểm đã chọn và bắt click (stopPropagation)
    nên sau mỗi lượt phải kiểm số badge; lệch thì bấm #sequenceResetBtn làm lại.
    """
    pts = [p.strip() for p in str(answer).split(",") if p.strip()]
    rect = page.evaluate("""() => {
        const img = document.querySelector('#sequenceCanvas img');
        const r = img.getBoundingClientRect();
        return { left: r.left, top: r.top, width: r.width, height: r.height };
    }""")
    for _ in range(3):
        for pt in pts:
            xs, _, ys = pt.partition(":")
            cx = rect["left"] + (float(xs) / img_w) * rect["width"]
            cy = rect["top"] + (float(ys) / img_h) * rect["height"]
            page.mouse.click(cx, cy)
            page.wait_for_timeout(160)
        if dem_badge_sequence(page) == len(pts):
            return True, f"đã bấm đủ {len(pts)} điểm theo thứ tự"
        page.locator("#sequenceResetBtn").click()
        page.wait_for_timeout(250)
    return False, f"chỉ đạt {dem_badge_sequence(page)}/{len(pts)} điểm sau 3 lần thử"


# ---------------------------------------------------------------------------
# Dispatch solver theo loại + vòng lặp nộp/xử lý MISMATCH
# ---------------------------------------------------------------------------

SOLVERS = {
    "text": solve_text,
    "math": solve_math,
    "slider": solve_slider,
    "image_grid": solve_image_grid,
    "sequence": solve_sequence,
    "audio": solve_audio,
}


def thuc_hien_hanh_dong(page, loai, ch, ma, args):
    """Thực hiện thao tác theo loại thử với đáp án đã xác minh. -> (ok, mo_ta)."""
    if loai in ("text", "math"):
        go_may(page, "#captchaInput", ma)
        return True, f"điền mã '{ma}'"
    if loai == "slider":
        max_x = int(ch.get("max_x") or 268)
        ok, cur = keo_slider_exact(page, int(ma), max_x)
        return ok, f"kéo trượt đến X={ma} (đạt {cur})"
    if loai == "image_grid":
        ids = [int(s) for s in str(ma).split(",") if s.strip()]
        n = chon_anh(page, ids)
        ok = n == len(ids)
        return ok, f"chọn các ô {ids} (đạt {n}/{len(ids)} ô chọn)"
    if loai == "sequence":
        return bam_thu_tu(page, ma, int(ch.get("count") or 0),
                          int(ch.get("width") or 320), int(ch.get("height") or 150))
    if loai == "audio":
        go_may(page, "#audioInput", ma)
        return True, f"điền mã nghe được '{ma}'"
    return False, f"loại không hỗ trợ: {loai}"


def doi_de(page, cap, key, args):
    """Bấm vào khung captcha để site tải thử thách mới (hành vi chuẩn của site:
    click/Enter trên #captchaContainer gọi loadCaptcha)."""
    try:
        page.locator("#captchaContainer").click(timeout=3000)
    except Exception:
        pass


def giai_mot_captcha(page, cap, idx, args, prev_key, expect_type=None):
    """Giải một captcha. Trả về (thanh_cong, mo_ta, anh_truoc) — anh_truoc là
    PNG bytes của màn hình TRƯỚC khi xử lý, giữ trong RAM để ghép ảnh xác nhận
    cuối cùng (không ghi ảnh lẻ ra đĩa).

    Kiến trúc phán đoán v2.0:
    - Chờ đề MỚI ỔN ĐỊNH (key khác prev_key, đúng loại, không còn capture mới
      trong ~1.2s) qua BankCapture.wait_latest_stable — tránh bắt phải đề sắp
      bị một fetch treo resolve muộn ghi đè.
    - Giải offline -> oracle Firestore -> CHỈ nộp đáp án đã confirm RIGHT.
    - Trước khi nộp: kiểm tra race — key trang đang hiển thị (__FETCH_LOG)
      phải còn đúng bằng key đã giải; trang rotate trong lúc giải thì bắt đề
      mới ổn định và giải lại (submit handler dùng currentKey TẠI THỜI ĐIỂM
      NỘP nên nộp đáp án lệch đề là vô ích).
    - Sau khi nộp: poll window.__VERIFY_LOG (bản vá verifyWithBank) đọc
      result.ok/session_id/error_code — NGUỒN SỰ THẬT DUY NHẤT, thay feedbackBox
      (sau rotate chữ MISMATCH cũ vẫn hiện trên đề mới -> đọc feedbackBox sai).
    """
    key, ch = cap.wait_latest_stable(prev_key, args.timeout, expect_type)
    if not ch:
        # Listener im lặng: vẫn có thể cứu bằng key trang ĐANG hiển thị —
        # GET thẳng bank/c/<key>.json thay vì bỏ chạy ngay.
        cur0 = lay_ky_hien_thi(page)
        if cur0 and cur0 != prev_key:
            item0 = cap.items.get(cur0) or cap.fetch_direct(cur0)
            if item0 and (expect_type is None or item0.get("type") == expect_type):
                key, ch = cur0, item0
    if not ch:
        return False, "không bắt được thử thách mới (bank/c/*.json im lặng)", None

    loai = ch.get("type")
    print(f"    Loại: {LOAI_HIEN_THI.get(loai, loai)} | key {str(key)[:10]}...")

    # Chờ trang RENDER đề đã bắt trước khi chụp "trước xử lý": response listener
    # bắt bank/c/*.json sớm hơn .then() của site — panel chỉ đổi sau khi
    # fetchChallenge resolve rồi showPanelForType chạy (đồng bộ trong cùng
    # microtask). Run #7 30/12 ảnh đúng chỉ nhờ cửa sổ ổn định 1.2s tình cờ
    # che phần render; chờ __FETCH_LOG khớp key + 250ms settle để không phụ
    # thuộc may mắn. Hết 8s vẫn chụp (đáp án đã có race-check bảo vệ).
    deadline = time.time() + 8
    while time.time() < deadline:
        try:
            if lay_ky_hien_thi(page) == key:
                break
        except Exception:
            break
        page.wait_for_timeout(150)
    page.wait_for_timeout(250)

    # Ảnh CỔNG + mã NGAY TRƯỚC khi xử lý — giữ trong RAM (bytes), không ghi
    # ra đĩa; thành công thì ghép với ảnh "sau" thành ĐÚNG 1 ảnh xác nhận.
    anh_truoc = chup_bytes(page)

    verify_timeout = max(args.timeout, 30)  # Firestore có khi phản hồi 12s+
    key_da_giai, ma = None, None
    for vong in range(1, args.max_rounds + 1):
        if key != key_da_giai or not ma:
            solver = SOLVERS.get(loai)
            if not solver:
                return False, f"loại không hỗ trợ: {loai}", anh_truoc
            t0 = time.time()
            cands = solver(ch)
            print(f"    Vòng {vong}: đề {str(key)[:10]}... giải offline {len(cands)} "
                  f"ứng viên ({time.time() - t0:.1f}s) — hỏi oracle...")
            ma = oracle_pick(ch.get("shard"), ch.get("key"), cands) if cands else None
            if not ma:
                # đề này không giải ra đáp án xác minh: bấm khung captcha để
                # site tải đề KHÁC (hành vi chuẩn của site) rồi thử tiếp
                doi_de(page, cap, key, args)
                k2, ch2 = cap.wait_latest_stable(key, args.timeout, expect_type)
                if not ch2:
                    cur3 = lay_ky_hien_thi(page)
                    if cur3 and cur3 != key:
                        item3 = cap.items.get(cur3) or cap.fetch_direct(cur3)
                        if item3 and (expect_type is None or item3.get("type") == expect_type):
                            k2, ch2 = cur3, item3
                if ch2:
                    key, ch = k2, ch2
                    loai = ch.get("type")
                    continue
                return False, (f"không tìm được đáp án đã xác minh cho loại {loai} "
                               f"({len(cands)} ứng viên)"), anh_truoc
            key_da_giai = key
            print(f"    Vòng {vong}: đáp án ĐÃ XÁC MINH '{ma}' -> thao tác")

        # Kiểm tra race trước khi nộp: trang có còn hiển thị đúng đề đã giải?
        # NẾU LỆCH: ADOPT trực tiếp đề trang đang hiển thị (đã capture sẵn —
        # mọi phản hồi bank/c/*.json đều qua response listener), KHÔNG chờ
        # "capture mới hơn": 2 fetch song song lúc khởi động (tự tải + bấm tab)
        # có thể resolve LỆCH THỨ TỰ trên mạng chập chờn, và khi đó
        # wait_latest_stable(prev_key) sẽ trả về lại đề CŨ => lặp vô hạn
        # cùng một đáp án (đã gặp thực tế: 12 vòng cùng đáp án C9CTH5).
        cur = lay_ky_hien_thi(page)
        if cur is not None and cur != key:
            item = cap.items.get(cur)
            if item:
                print(f"    Vòng {vong}: [!] trang hiển thị đề {str(cur)[:10]}... "
                      f"khác đề đã giải {str(key)[:10]}... — adopt đề của trang")
                key, ch = cur, item
                loai = ch.get("type")
                key_da_giai, ma = None, None
                continue
            # Key trang đang hiển thị chưa capture: GET THẲNG bank/c/<key>.json
            # (file tĩnh công khai) rồi adopt — KHÔNG dứt vòng bấm doi_de chờ
            # site fetch lại (fetch lại có thể trùng HTTP cache, listener lại
            # bỏ lỡ). Run text 30/12: 5/8 vòng chạy vì đường này.
            item = cap.fetch_direct(cur)
            if item and (expect_type is None or item.get("type") == expect_type):
                print(f"    Vòng {vong}: [!] trang hiển thị đề {str(cur)[:10]}... "
                      f"chưa capture — GET thẳng bank/c adopt")
                key, ch = cur, item
                loai = ch.get("type")
                key_da_giai, ma = None, None
                continue
            print(f"    Vòng {vong}: [!] trang đổi đề {str(cur)[:10]}... "
                  f"(chưa capture, GET thẳng cũng hụt) — ép site tải mới")
            doi_de(page, cap, cur, args)
            k2, ch2 = cap.wait_latest_stable(cur, args.timeout, expect_type)
            if not ch2:
                return False, f"vòng {vong}: mất đề sau khi trang rotate", anh_truoc
            key, ch = k2, ch2
            loai = ch.get("type")
            key_da_giai, ma = None, None
            continue

        ok, mo_ta = thuc_hien_hanh_dong(page, loai, ch, ma, args)
        if not ok:
            return False, mo_ta, anh_truoc

        n_truoc = page.evaluate("() => (window.__VERIFY_LOG || []).length")
        page.locator("#submitBtn").click()
        entry = cho_verify_log(page, n_truoc, verify_timeout)
        if entry is None:
            return False, f"vòng {vong}: không có phản hồi xác minh sau khi nộp", anh_truoc

        res = entry.get("result") or {}
        if res.get("ok"):
            sid = res.get("session_id") or "?"
            print(f"    Vòng {vong}: XÁC MINH OK — {sid}")
            return True, f"{mo_ta} (xác minh OK, {sid})", anh_truoc

        err = res.get("error_code") or "UNKNOWN"
        print(f"    Vòng {vong}: xác minh KHÔNG OK [{err}] — chờ site tải đề mới")
        # Simulator bắt buộc MISMATCH (và các mã rotate khác) -> site tự tải đề
        # mới; chờ đề mới ổn định, không thấy thì bấm khung ép tải.
        k2, ch2 = cap.wait_latest_stable(key, min(args.timeout, 10), expect_type)
        if not ch2:
            # Site rotate nhưng đề mới không nằm trong cap.items (response bị
            # bỏ lỡ) -> đọc key trang đang hiển thị, thiếu thì GET thẳng.
            cur2 = lay_ky_hien_thi(page)
            if cur2 and cur2 != key:
                item2 = cap.items.get(cur2) or cap.fetch_direct(cur2)
                if item2 and (expect_type is None or item2.get("type") == expect_type):
                    k2, ch2 = cur2, item2
        if not ch2:
            doi_de(page, cap, key, args)
            k2, ch2 = cap.wait_latest_stable(key, args.timeout, expect_type)
        if not ch2:
            return False, f"vòng {vong}: [{err}] và site không tải đề mới", anh_truoc
        key, ch = k2, ch2
        loai = ch.get("type")  # tab random có thể đổi loại sau khi rotate
        key_da_giai, ma = None, None
    return False, f"hết {args.max_rounds} vòng vẫn chưa thành công", anh_truoc


def quay_lai_cong(page, args):
    """Bấm #retryBtn (fallback: reload trang) để về cổng giải captcha kế tiếp."""
    try:
        page.locator("#retryBtn").click(timeout=5000)
    except Exception:
        page.reload(wait_until="domcontentloaded", timeout=args.timeout * 1000)
    try:
        page.wait_for_function(JS_GATE_READY, timeout=args.timeout * 1000)
    except Exception:
        page.reload(wait_until="domcontentloaded", timeout=args.timeout * 1000)
        page.wait_for_function(JS_GATE_READY, timeout=args.timeout * 1000)
    page.wait_for_timeout(400)
    return True


def main():
    parser = argparse.ArgumentParser(
        description="Tự động giải CAPTCHA https://gialapcaptcha.web.app/ — đủ 7 loại, "
                    "mặc định chạy 1 lượt rồi kết thúc (kiến trúc v2.0: bắt đề "
                    "bank/c/*.json + giải offline + oracle Firestore)."
    )
    parser.add_argument("--so-luong", type=int, default=None,
                        help="số captcha cần giải; mặc định = 1 lượt (đủ 7 loại, "
                             "mỗi loại 1 lần); 0 = chạy đến Ctrl+C")
    parser.add_argument("--loai", default="chuoi",
                        choices=["chuoi", "text", "math", "slider", "image_grid",
                                 "sequence", "audio", "random"],
                        help="loại captcha: chuoi (luân phiên 7 loại) hoặc một loại cụ thể")
    parser.add_argument("--headless", action="store_true",
                        help="ẩn cửa sổ trình duyệt (mặc định CÓ HIỂN THỊ)")
    parser.add_argument("--max-rounds", type=int, default=12,
                        help="số vòng nộp tối đa cho mỗi captcha")
    parser.add_argument("--max-captchas", type=int, default=100,
                        help="guard: dừng sau N captcha khi --so-luong 0")
    parser.add_argument("--timeout", type=int, default=15, help="giây chờ mỗi bước")
    parser.add_argument("--url", default=URL_DEFAULT, help="URL cổng captcha")
    args = parser.parse_args()

    # Không truyền --so-luong = chạy đúng 1 lượt rồi kết thúc.
    # Chuỗi (mặc định): 1 lượt = đủ 7 loại, mỗi loại 1 lần.
    # Loại cụ thể: 1 lượt = 1 captcha của loại đó.
    mac_dinh_1_luot = args.so_luong is None
    if mac_dinh_1_luot:
        args.so_luong = len(LOAI_CHUOI) if args.loai == "chuoi" else 1

    from playwright.sync_api import sync_playwright

    da_giai = 0
    exit_code = 1
    if mac_dinh_1_luot:
        so_ml = ("1 lượt rồi kết thúc — đủ 7 loại, mỗi loại 1 lần"
                 if args.loai == "chuoi"
                 else f"1 lượt rồi kết thúc — 1 captcha loại {args.loai}")
    elif args.so_luong:
        so_ml = f"{args.so_luong} captcha"
    else:
        so_ml = "vô hạn (Ctrl+C để dừng)"
    print(f"[*] Cổng: {args.url}")
    print(f"[*] Chế độ: {'ẩn (headless)' if args.headless else 'HIỂN THỊ trình duyệt'} | "
          f"loại: {args.loai} | số lượng: {so_ml}")

    # Làm nóng OCR trước khi vào vòng lặp: lần nạp model đầu tiên mất ~30-40s,
    # không được để thời gian đó ăn vào thời gian sống của thử thách.
    try:
        print("[*] Làm nóng PaddleOCR...")
        t_ocr = time.time()
        get_ocr()
        print(f"    [OK] OCR sẵn sàng ({time.time() - t_ocr:.1f}s)")
    except Exception as exc:
        print(f"[!] Không làm nóng được OCR: {exc} (sẽ nạp lại khi cần)")

    cap = BankCapture()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=args.headless)
        context = browser.new_context()
        page = context.new_page()
        # Bản vá VERIFY_PATCH_JS phải chạy TRƯỚC mọi script của trang -> cài
        # qua init script (sống qua mọi reload, tự chờ CaptchaService xuất hiện).
        page.add_init_script(VERIFY_PATCH_JS)
        cap.attach(page)
        try:
            print("[*] Đang mở trang...")
            page.goto(args.url, wait_until="domcontentloaded",
                      timeout=args.timeout * 1000)
            page.wait_for_timeout(800)

            loai_idx = 0
            while True:
                if args.max_captchas and da_giai >= args.max_captchas:
                    print(f"[*] Đạt guard --max-captchas {args.max_captchas}, dừng.")
                    exit_code = 0
                    break

                idx = da_giai + 1
                if args.loai == "chuoi":
                    loai = LOAI_CHUOI[loai_idx % len(LOAI_CHUOI)]
                    loai_idx += 1
                else:
                    loai = args.loai

                # Ghi nhớ key hiện tại (đề tự tải khi mở trang) để chờ đề MỚI
                prev_key = cap.latest()
                bam_tab(page, loai)
                print(f"[*] Captcha #{idx}: bấm tab {LOAI_HIEN_THI.get(loai, loai)}")

                thanh_cong, mo_ta, anh_truoc = giai_mot_captcha(
                    page, cap, idx, args, prev_key,
                    expect_type=None if loai == "random" else loai)
                if not thanh_cong:
                    print(f"[X] Captcha #{idx} THẤT BẠI: {mo_ta}")
                    exit_code = 1
                    break

                da_giai += 1
                # ĐÚNG 1 ẢNH duy nhất mỗi captcha thành công: ghép đề (trước
                # xử lý) với thông báo thành công — không tạo ảnh lẻ nào khác.
                anh_sau = chup_bytes(page)
                p_xn = ghep_anh_xac_nhan(
                    anh_truoc, anh_sau,
                    OUT_DIR / f"xacnhan_{idx:02d}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png",
                )
                sid = page.evaluate(
                    "() => (document.getElementById('sessionIdValue').textContent || '').trim()"
                )
                print(f"[OK] Captcha #{idx} THÀNH CÔNG ({sid}) — {mo_ta}")
                print(f"     Ảnh: {p_xn.name}")

                if args.so_luong and da_giai >= args.so_luong:
                    exit_code = 0
                    break

                if not quay_lai_cong(page, args):
                    print("[X] Không quay lại được cổng cho captcha kế tiếp")
                    exit_code = 1
                    break
        except KeyboardInterrupt:
            print("\n[!] Nhận Ctrl+C — dừng lại.")
            exit_code = 130
        except Exception as exc:
            print(f"[X] Lỗi không mong muốn: {exc}")
            exit_code = 2
        finally:
            try:
                browser.close()
            except Exception:
                pass

    if exit_code == 0:
        print(f"[*] Hoàn tất: đã giải {da_giai} captcha. Ảnh lưu tại {OUT_DIR}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())