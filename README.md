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
1. Xuất trang bài học từ Notion dạng **Markdown & CSV** (tệp `.zip` chứa `.md` + thư mục ảnh) và đặt vào `workspace/input/`.
2. Chạy bước tiền xử lý tất định (URL-decode ảnh tiếng Việt, đổi LaTeX sang MathJax Anki, gắn breadcrumb nguồn và gom gói prompt):
   ```bash
   ump-anki prepare workspace/input/bai_hoc.zip --module TIMMACH --type mcq --output workspace/output
   ```
3. Đưa `workspace/output/agent_prompt_pack_timmach.md` kèm ảnh trong `workspace/output/media/` cho AI Agent của bạn để sinh tệp `.tsv`.
4. Kiểm định 0% lỗi vỡ cột trước khi nhập vào Anki:
   ```bash
   ump-anki validate workspace/output/timmach_mcq.tsv --type mcq --media-dir workspace/output/media
   ```

### Chế độ 2: Python CLI tự động qua Gemini API
1. Tạo tệp `.env` từ mẫu:
   ```bash
   cp .env.example .env
   ```
   Sau đó điền `GEMINI_API_KEY` vào `.env`.
2. Chạy toàn bộ quy trình 5 pha tự động (Structured Outputs JSON → QA Validator → TSV):
   ```bash
   ump-anki generate workspace/input/bai_hoc.zip --module TIMMACH --type both --output workspace/output
   ```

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

## Cách đẩy lên một Repository mới trên GitHub

### Cách A: Dùng GitHub CLI (`gh`) — Nhanh nhất
```bash
cd ump-notion-to-anki
git init -b main
git add .
git commit -m "feat: initialize UMP Notion-to-Anki hybrid pipeline"
gh repo create ump-notion-to-anki --public --source=. --remote=origin --push
```

### Cách B: Dùng Git tiêu chuẩn
1. Tạo một repository trống mới tên `ump-notion-to-anki` trên GitHub (không chọn khởi tạo sẵn README/.gitignore/License).
2. Chạy tại thư mục dự án:
   ```bash
   cd ump-notion-to-anki
   git init -b main
   git add .
   git commit -m "feat: initialize UMP Notion-to-Anki hybrid pipeline"
   git remote add origin https://github.com/<USERNAME>/ump-notion-to-anki.git
   git push -u origin main
   ```
