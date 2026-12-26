# Chính sách Đóng Nguồn & Cách ly Kiến thức Bổ sung (Closed-World & Quarantine Policy)

## 1. Nguyên tắc Đóng Nguồn tuyệt đối cho Câu hỏi & Đáp án
1. **Không thêm – không bớt – không suy diễn ngoài bài:** Toàn bộ dữ kiện cốt lõi dùng để đặt câu hỏi (`Question` / `Cau hoi`) và toàn bộ nội dung đáp án đúng (`Correct_answer` + phương án đúng / `Dap an`) phải xuất phát **100% từ văn bản và hình ảnh** trong tệp Markdown Notion do người dùng cung cấp.
2. **Bảo toàn 100% đơn vị kiến thức (Zero-Omission):** Trước khi sinh thẻ, phải liệt kê đầy đủ các Đơn vị Kiến thức Nguyên tử (Atomic Knowledge Units – AKU) từ cả văn bản, bảng biểu, callout và nội dung trích xuất từ hình ảnh. Mọi AKU phải được phủ bởi ít nhất 1 thẻ Anki.
3. **Tình huống lâm sàng có kiểm soát (Controlled Clinical Framing):** Khi xây dựng câu hỏi tình huống kiểu UMP cho thẻ `MCQ - KIET`, chỉ được dùng các triệu chứng/dấu hiệu/CLS có trong bài soạn để dẫn về đúng đáp án trong bài. Tuyệt đối không tự bịa thêm triệu chứng đặc hiệu ngoài bài làm sai lệch chẩn đoán hoặc thay đổi trọng tâm kiến thức.

## 2. Thứ tự ưu tiên xây dựng phương án nhiễu (MCQ Distractors)
- **Ưu tiên 1 (Internal Distractors):** Lấy từ các thực thể, thuốc, cơ chế, mốc giải phẫu cùng nhóm có mặt ngay trong tệp Notion.
- **Ưu tiên 2 (Controlled Perturbation):** Đảo chiều tăng ↔ giảm, hoán đổi cặp khái niệm liền kề trong bài, hoặc thay đổi mốc thời gian/vị trí sát cạnh.
- **Ưu tiên 3 (Standard Medical Fallback):** Chỉ áp dụng khi một mục bài quá ngắn không đủ 3 phương án nhiễu nội bộ; dùng khái niệm y khoa chuẩn cùng phạm trù làm phương án sai rõ ràng và giải thích tường minh lý do loại trừ.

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
