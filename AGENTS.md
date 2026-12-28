# Hướng dẫn vận hành cho AI Agent (`ump-notion-to-anki`)

Khi người dùng yêu cầu tạo bộ thẻ Anki từ bài soạn Notion trong kho mã nguồn này, AI Agent phải tuân thủ nghiêm ngặt quy trình 5 pha:

1. **Đọc luật nghiệp vụ trước khi làm việc:**
   - `rules/ump_exam_logic.md`
   - `rules/closed_world_policy.md`
   - `rules/slide_notes_logic.md` (khi đầu vào là slide bài giảng + ghi chú viết tay)
   - `rules/verified_sources.yaml`
   - `schemas/models.py`
2. **Pha 1 – Tiền xử lý tất định:** Chạy lệnh:
   ```bash
   ump-anki prepare <duong_dan_file_notion_hoac_pdf> --module <MA_HOC_PHAN> --type <mcq|cloze|both> --difficulty <all|foundation|clinical|high_order> --output workspace/output
   ```
   *(Khi đầu vào là PDF/PPTX slide có ghi chú viết tay, áp dụng quy trình 5 lớp trong `rules/slide_notes_logic.md`: tách text layer + render ảnh từng slide, phân định 4 nhóm slide đặc biệt [Mục tiêu, Clicker, Thông điệp quan trọng, Sơ đồ hình/Phụ lục], nối ngữ cảnh xuyên slide qua `Global Lesson Map`, hợp nhất ghi chú tay/`uncertainty_flags`, rồi mới phân rã AKU).*
3. **Pha 2 – Phân rã AKU Đa bậc Nhận thức:** Đọc `workspace/output/parsed_<module>.json` và toàn bộ hình ảnh trong `workspace/output/media/`, lập danh sách AKU không bỏ sót chi tiết nào, gắn `bloom_level` & `target_bloom_levels` (áp dụng **Phủ kép 2 lớp**: Lớp Nền `[Ghi nhớ]`/`[Thông hiểu]` + Lớp Thi UMP `[Vận dụng]`/`[Vận dụng cao]` cho kiến thức trọng tâm, Clicker và liên kết xuyên slide).
4. **Pha 3 & 4 – Sinh thẻ đúng Schema, Đúng định dạng yêu cầu, Chuẩn nhiễu UMP & Quy tắc Đóng nguồn:**
   - **Tôn trọng cứng định dạng thẻ người dùng chọn (`mcq` | `cloze` | `both`):** Khi người dùng yêu cầu `mcq`, mọi AKU ở cả 4 bậc (`[Ghi nhớ]`, `[Thông hiểu]`, `[Vận dụng]`, `[Vận dụng cao]`) đều phải sinh thành `MCQ - KIET`; không tự ý chuyển sang `Cloze card - KIET`.
   - `MCQ - KIET` (12 cột): `id | Question | A | B | C | D | E | Correct_answer | explanation | image | source | my note`
     - Các cột `A`–`E` **không** viết tiền tố `A. `, `B. `...; ưu tiên 3 kỹ thuật nhiễu UMP (Ma trận 2×2, Bẫy nửa đúng–nửa sai đối xứng, Bẫy ngộ nhận thường thức hợp lý).
     - `explanation` bắt buộc mở đầu bằng nhãn bậc nhận thức (`<b>[Ghi nhớ]</b>`, `<b>[Thông hiểu]</b>`, `<b>[Vận dụng]</b>`, `<b>[Vận dụng cao]</b>`). Kiến thức bổ sung chính thống đặt thành khối riêng trong `explanation` sau `<hr>`.
   - `Cloze card - KIET` (10 cột): `id | Cau hoi | Dap an | Clinical_Note | Image | Source | Giai thich | Co che | note | my note`
     - `Cau hoi` bắt buộc dùng cú pháp Cloze Anki chuẩn `{{c1::...}}`.
     - `Giai thich` mở đầu bằng nhãn bậc nhận thức (`<b>[Ghi nhớ]</b>`, `<b>[Thông hiểu]</b>`, `<b>[Vận dụng]</b>`, `<b>[Vận dụng cao]</b>`). Kiến thức bổ sung chính thống đặt trong trường `note`.
   - `Source` / `source`: ghi đường dẫn mục bài Notion/Slide (ghi đủ các slide nếu tổng hợp xuyên slide) + tên nguồn chính thống (nếu thẻ có trích dẫn nguồn ngoài).
   - `my note`: luôn để trống `""`.
5. **Pha 5 – Kiểm định bắt buộc & đóng gói ZIP trước khi bàn giao:**
   ```bash
   ump-anki validate workspace/output/<file>.tsv --type <mcq|cloze> --media-dir workspace/output/media --strict
   ump-anki bundle workspace/output/<file>.tsv --media-dir workspace/output/media --output workspace/output/<module>_anki_bundle.zip
   ```
   Chỉ bàn giao tệp `.zip` khi kết quả kiểm định trả về `[PASS]`.
