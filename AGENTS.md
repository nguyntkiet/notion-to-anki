# Hướng dẫn vận hành cho AI Agent (`ump-notion-to-anki`)

Khi người dùng yêu cầu tạo bộ thẻ Anki từ bài soạn Notion trong kho mã nguồn này, AI Agent phải tuân thủ nghiêm ngặt quy trình 5 pha:

1. **Đọc luật nghiệp vụ trước khi làm việc:**
   - `rules/ump_exam_logic.md`
   - `rules/closed_world_policy.md`
   - `rules/verified_sources.yaml`
   - `schemas/models.py`
2. **Pha 1 – Tiền xử lý tất định:** Chạy lệnh:
   ```bash
   ump-anki prepare <duong_dan_file_notion> --module <MA_HOC_PHAN> --type <mcq|cloze|both> --output workspace/output
   ```
3. **Pha 2 – Phân rã AKU:** Đọc `workspace/output/parsed_<module>.json` và toàn bộ hình ảnh trong `workspace/output/media/`, lập danh sách AKU không bỏ sót chi tiết nào.
4. **Pha 3 & 4 – Sinh thẻ đúng Schema & Quy tắc Đóng nguồn:**
   - `MCQ - KIET` (12 cột): `id | Question | A | B | C | D | E | Correct_answer | explanation | image | source | my note`
     - Các cột `A`–`E` **không** viết tiền tố `A. `, `B. `...
     - Kiến thức bổ sung chính thống đặt thành khối riêng trong `explanation` sau `<hr>`.
   - `Cloze card - KIET` (10 cột): `id | Cau hoi | Dap an | Clinical_Note | Image | Source | Giai thich | Co che | note | my note`
     - `Cau hoi` bắt buộc dùng cú pháp Cloze Anki chuẩn `{{c1::...}}`.
     - Kiến thức bổ sung chính thống đặt trong trường `note`.
   - `Source` / `source`: ghi đường dẫn mục bài Notion + tên nguồn chính thống (nếu thẻ có trích dẫn nguồn ngoài).
   - `my note`: luôn để trống `""`.
5. **Pha 5 – Kiểm định bắt buộc & đóng gói ZIP trước khi bàn giao:**
   ```bash
   ump-anki validate workspace/output/<file>.tsv --type <mcq|cloze> --media-dir workspace/output/media --strict
   ump-anki bundle workspace/output/<file>.tsv --media-dir workspace/output/media --output workspace/output/<module>_anki_bundle.zip
   ```
   Chỉ bàn giao tệp `.zip` khi kết quả kiểm định trả về `[PASS]`.
