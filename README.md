# UMP Notion-to-Anki (Hybrid Architecture)

Bộ công cụ mã nguồn mở chuyển đổi bài soạn **Markdown (`.md`) + hình ảnh xuất từ Notion** thành bộ thẻ Anki `.tsv` chuẩn hóa theo **tư duy ra đề Trường Y – Đại học Y Dược TP.HCM (UMP)**.

Hỗ trợ chính xác hai Note Type:
- **`Cloze card - KIET` (10 cột):** `id`, `Cau hoi`, `Dap an`, `Clinical_Note`, `Image`, `Source`, `Giai thich`, `Co che`, `note`, `my note`
- **`MCQ - KIET` (12 cột):** `id`, `Question`, `A`, `B`, `C`, `D`, `E`, `Correct_answer`, `explanation`, `image`, `source`, `my note`

---

## Kiến trúc Lai 4 tầng (Hybrid Architecture)

```text
ump-notion-to-anki/
├── AGENTS.md                 # Hướng dẫn cho AI Agent (Copilot, Antigravity, Codex, Cursor...)
├── rules/                    # Tầng 1: Luật nghiệp vụ (dễ dàng chỉnh sửa bằng Markdown/YAML)
│   ├── ump_exam_logic.md
│   ├── closed_world_policy.md
│   ├── verified_sources.yaml
│   └── prompts/
├── schemas/                  # Tầng 2: Pydantic Schema cứng cho 2 Note Type
│   └── models.py
├── src/ump_anki/             # Tầng 3: Bộ xử lý Python (Parser, Media, LLM Client, Validator, Exporter)
├── tests/                    # Tầng 4: Kiểm thử tự động
└── workspace/                # Thư mục làm việc cục bộ (đã nằm trong .gitignore)
```

---

## Cài đặt

Yêu cầu Python **3.10+**:

```bash
# Tạo môi trường ảo (khuyên dùng)
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

# Cài đặt bản tiêu chuẩn (Chế độ Hybrid 1: Prepare + Validate)
pip install -e .

# Hoặc cài kèm Gemini SDK (Chế độ Hybrid 2: Tự động gọi API)
pip install -e ".[gemini]"
```

---

## Cách sử dụng

### Chế độ 1: Hybrid Agent (Không cần API Key)
1. Xuất trang bài học từ Notion dạng **Markdown & CSV** (tệp `.zip` chứa `.md` + thư mục ảnh) và đặt vào `workspace/input/` (hoặc truyền trực tiếp tệp `.md`, **tệp Slide `.pdf`** kèm ghi chú viết tay, thư mục, hay tệp ảnh rời `.png`/`.jpg`).
2. Chạy bước tiền xử lý tất định (URL-decode ảnh tiếng Việt, tách text layer + render ảnh từng trang slide PDF, đổi LaTeX sang MathJax Anki, gắn breadcrumb nguồn và gom gói prompt):
   ```bash
   ump-anki prepare workspace/input/bai_hoc.zip --module TIMMACH --type mcq --output workspace/output
   ```
   *(Thêm `--no-external-notes` nếu muốn đóng nguồn tuyệt đối 100%, không cho phép bổ sung kiến thức ngoài vào `note`/`explanation`.)*
3. Đưa `workspace/output/agent_prompt_pack_timmach.md` kèm ảnh trong `workspace/output/media/` cho AI Agent của bạn để sinh tệp `.tsv`.
4. Kiểm định 0% lỗi vỡ cột & chất lượng đề UMP trước khi nhập vào Anki, sau đó xuất gói **`.apkg`** (nhập 1 bước vào Anki) và/hoặc **`.zip`** (chứa `.tsv` + `media/` để gửi riêng):
   ```bash
   ump-anki validate workspace/output/timmach_mcq.tsv --type mcq --media-dir workspace/output/media --strict
   ump-anki apkg workspace/output/timmach_mcq.tsv --media-dir workspace/output/media --deck "UMP::TIMMACH" --output workspace/output/timmach_anki_deck.apkg
   ump-anki bundle workspace/output/timmach_mcq.tsv --media-dir workspace/output/media --output workspace/output/timmach_anki_bundle.zip
   ```
   *(Cờ `--strict` bật kiểm định nghiêm ngặt: thiếu ảnh trong `media/`, nguồn ngoài danh mục Whitelist, phương án lười biếng, thiếu định dạng phủ định `<b>KHÔNG</b>`/`<b>SAI</b>`/`<b>NGOẠI TRỪ</b>`, hoặc sai khoang cách ly đều bị báo `[FAIL]`.)*

### Chế độ 2: Python CLI tự động qua Gemini API
1. Tạo tệp `.env` từ mẫu:
   ```bash
   cp .env.example .env
   ```
   Sau đó điền `GEMINI_API_KEY` vào `.env`.
2. Chạy toàn bộ quy trình 5 pha tự động (Structured Outputs JSON → Zero-Omission Retry → QA Validator Strict → xuất cả `.apkg` và `.zip`):
   ```bash
   ump-anki generate workspace/input/bai_hoc.zip --module TIMMACH --type both --output workspace/output
   ```
   - Dùng `--difficulty {all,foundation,clinical,high_order}` (cả ở `prepare` và `generate`) để chọn phổ tư duy: `all` (mặc định – phủ kép đủ 4 bậc *Ghi nhớ, Thông hiểu, Vận dụng, Vận dụng cao*), `foundation` (*Nhớ + Hiểu*), `clinical` (*Hiểu + Vận dụng + Vận dụng cao*), `high_order` (*chuyên Vận dụng + Vận dụng cao*). Gói `.apkg` tự động gắn tag `bloom::1_ghi_nho` .. `bloom::4_van_dung_cao` để lọc ôn nhanh trong Anki.
   - Dùng `--checkpoint` để dừng sau bước phân rã AKU và tạo báo cáo duyệt nhanh các điểm chữ mờ (`uncertainty_flags`), câu `Clicker` và chi tiết đặc biệt (`P0_special`), sau đó chạy tiếp với `--from-akus workspace/output/akus_timmach.json`.
   - Dùng `ump-anki review-akus workspace/output/akus_timmach.json` để tạo lại báo cáo Checkpoint bất cứ lúc nào.
   - Hỗ trợ thêm `--no-external-notes` nếu muốn cấm AI thêm kiến thức ngoài bài soạn.

---

## Nhập vào Anki (Anki 2.1.54+ / 25.x)
1. Chép toàn bộ ảnh trong `workspace/output/media/` vào thư mục `collection.media` của Anki (Windows: `%APPDATA%\Anki2\<Profile>\collection.media`).
2. Trong Anki chọn **File → Import** và chọn tệp `.tsv`.
3. Nhờ 4 dòng header chuẩn (`#separator:tab`, `#html:true`, `#notetype:...`, `#columns:...`), Anki sẽ tự động nhận đúng Note Type và ánh xạ chính xác 10 hoặc 12 cột.

---

## Chạy kiểm thử tự động

```bash
python -m unittest discover -s tests -v
```

---

## Đồng bộ Repository

```bash
git clone https://github.com/nguyntkiet/notion-to-anki.git
cd notion-to-anki
pip install -e .
```
