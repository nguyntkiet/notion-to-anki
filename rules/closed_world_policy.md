# Chính sách Đóng Nguồn & Cách ly Kiến thức Bổ sung (Closed-World & Quarantine Policy)

## 1. Nguyên tắc Đóng Nguồn tuyệt đối cho Câu hỏi & Đáp án
1. **Không thêm – không bớt – không suy diễn ngoài bài:** Toàn bộ dữ kiện cốt lõi dùng để đặt câu hỏi (`Question` / `Cau hoi`) và toàn bộ nội dung đáp án đúng (`Correct_answer` + phương án đúng / `Dap an`) phải xuất phát **100% từ văn bản và hình ảnh** trong tệp Markdown Notion do người dùng cung cấp.
2. **Bảo toàn 100% đơn vị kiến thức (Zero-Omission):** Trước khi sinh thẻ, phải liệt kê đầy đủ các Đơn vị Kiến thức Nguyên tử (Atomic Knowledge Units – AKU) từ cả văn bản, bảng biểu, callout và nội dung trích xuất từ hình ảnh. Mọi AKU phải được phủ bởi ít nhất 1 thẻ Anki.
3. **Tình huống lâm sàng có kiểm soát (Controlled Clinical Framing):**
   - Cho phép dựng bối cảnh bệnh nhân tự nhiên như đề thi UMP thật ở bậc `[Vận dụng]` và `[Vận dụng cao]`, sử dụng: **(a)** các triệu chứng, dấu hiệu thực thể, nhãn tiếng Anh/tiếng Việt có trên cả văn bản lẫn hình vẽ/sơ đồ trong bài (VD: *Exophthalmos*, *Bradycardia/Tachycardia*, *Myxoedemic face*, *Weight loss*...), và **(b)** thông tin nhân khẩu học – bối cảnh lâm sàng chuẩn mực gắn trực tiếp với chỉ định/chống chỉ định/độc tính nêu trong bài (tuổi, giới, tam cá nguyệt thai kỳ, đang cho con bú, chuẩn bị phẫu thuật, bệnh nền gan/tim mạch).
   - **Ranh giới cứng:** Mọi dữ kiện quyết định đáp án đúng và bản chất lời giải phải xuất phát **100% từ tài liệu nguồn**; tuyệt đối không đưa vào các xét nghiệm/triệu chứng ngoại lai buộc người học phải dùng kiến thức ngoài bài mới chọn được đáp án.

## 2. Thứ tự ưu tiên xây dựng phương án nhiễu (MCQ Distractors)
- **Ưu tiên 1 (UMP Matrix & Half-Truth Traps):** Tổ hợp ma trận 2×2 (`[Lựa chọn A/B] × [Lý giải X/Y]`) hoặc bẫy *"đúng một nửa – sai một nửa"* đối xứng được lắp ghép trực tiếp từ các thuộc tính có mặt trong bài học.
- **Ưu tiên 2 (Internal Distractors & Controlled Perturbation):** Lấy từ các thuốc, thực thể, cơ chế, bước sơ đồ cùng nhóm trong bài; hoặc đảo chiều tăng ↔ giảm, ngắn ↔ dài, hoán đổi cặp khái niệm dễ nhầm (VD: T3 ↔ T4, PTU ↔ Methimazole, tia $\beta$ ↔ tia $\gamma$).
- **Ưu tiên 3 (Plausible Misconception & Standard Medical Fallback):** Dùng ngộ nhận thường thức hợp lý (VD: *"an toàn vì nguồn gốc tự nhiên"*, *"ngắn hạn vì gây ung thư"*) hoặc khái niệm y khoa chuẩn cùng phạm trù làm phương án sai rõ ràng khi mục bài quá ngắn, đồng thời giải thích tường minh lý do loại trừ.

## 3. Cách ly Kiến thức Bổ sung từ Nguồn Chính thống (External Knowledge Quarantine)
1. **Chỉ bổ sung khi thực sự có giá trị học thuật:** Dùng để giải thích cơ chế sâu giúp hiểu bản chất, kết nối lâm sàng rõ ràng hơn, hoặc cảnh báo sai khác so với y văn chính thống.
2. **Khoang chứa bắt buộc theo từng Card Type:**
   - Với **`Cloze card - KIET`**: Mọi kiến thức bổ sung ngoài tệp Notion đặt **duy nhất tại trường `note`**. Các trường `Giai thich` và `Co che` phải bám sát bài soạn Notion.
   - Với **`MCQ - KIET`**: Mọi kiến thức bổ sung ngoài tệp Notion đặt thành một **khối tách biệt ở cuối trường `explanation`**, ngăn cách bằng thẻ `<hr>` và gắn tiêu đề `<b>[Bổ sung chính thống – Nguồn: ...]</b>`.
   - **Trường `my note`** ở cả 2 loại thẻ luôn **ĐỂ TRỐNG HOÀN TOÀN (`""`)**.
3. **Xử lý mâu thuẫn giữa bài soạn và y văn (Conflict Handling):**
   - **Tuyệt đối không tự ý sửa đáp án** khác với tài liệu người dùng đưa (nhằm đảm bảo khớp đáp án thi bộ môn).
   - Giữ nguyên câu hỏi và đáp án theo tệp Notion, đồng thời thêm mục cảnh báo bắt đầu bằng nhãn **`[Lưu ý đối chiếu y văn]`** trong trường `note` (Cloze) hoặc khối bổ sung của `explanation` (MCQ), ghi rõ nội dung chuẩn từ nguồn chính thống kèm trích dẫn chính xác.
4. **Quy ước ghi trường `Source` / `source`:**
   - Luôn ghi đường dẫn truy vết chính xác trong tệp Notion: `TenFile.md > Heading H1 > Heading H2`.
   - Khi thẻ có trích dẫn nguồn sách/hướng dẫn chính thống trong `note` (Cloze) hoặc `explanation` (MCQ), **nối thêm tên nguồn trích dẫn** ngay vào trường `Source` / `source` (ngăn cách bởi ` | `).
   - Ví dụ: `SinhLy_TimMach.md > II. Chu chuyển tim > Tiền tải | Guyton and Hall Textbook of Medical Physiology (14th ed., Ch. 9)`.
