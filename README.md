# Santa 2026 - The Elf Calculator

Tóm tắt đề bài Kaggle: <https://www.kaggle.com/competitions/santa-2026/overview>

## Mô tả bài toán

Mỗi trạm làm đồ chơi cần tạo ra một danh sách các số mục tiêu (target numbers) chính xác. "Máy tính Elf" của xưởng chỉ có thể lưu **48 giá trị** tại một thời điểm. Mỗi lệnh thực hiện một phép toán số học giữa hai giá trị đang lưu và ghi kết quả vào một ô nhớ (register).

Nhiệm vụ: viết chương trình **ngắn nhất có thể** cho **1.000 bài toán (puzzle)**.

Máy tính chỉ hỗ trợ 4 phép toán cơ bản: `+`, `-`, `*`, `/` (chia đúng). Mục tiêu là sinh ra các số mục tiêu lớn từ các giá trị khởi đầu nhỏ với tổng số lệnh ít nhất.

## Cách tính điểm

- Chấm bằng cách chạy lại chương trình số học cho từng puzzle trong **1.000 puzzle tính điểm**.
- **Điểm = tổng số lệnh** trên toàn bộ 1.000 chương trình. **Càng thấp càng tốt.**
- Không có chia bảng xếp hạng public/private.
- Mỗi lệnh tính 1 điểm, kể cả lệnh dùng cùng một nguồn hai lần, tạo ra giá trị đã tính trước đó, hoặc chạy sau khi đã phủ đủ mọi target.
- Mọi lệnh phải hợp lệ. **Không có điểm thành phần.** Mỗi chương trình phải tuân thủ luật máy tính và sinh ra **mọi target ít nhất một lần**. Nếu có bất kỳ chương trình nào không hợp lệ, submission bị từ chối.

Công thức:

$$
Score = \sum_{p=1}^{1000} |program_p|
$$

## Định dạng submission

- Nộp file CSV UTF-8 với đúng 2 cột: `id`, `program` (theo đúng thứ tự).
- Phải có đủ mọi ID từ `scored_0001` đến `scored_1000`, mỗi ID đúng một lần. Thứ tự dòng không ảnh hưởng điểm.

Mỗi ô `program` là một mảng JSON các lệnh. Mỗi lệnh là mảng 4 phần tử:

```json
["+", 0, 1, 2]
```

Ý nghĩa ví dụ: cộng giá trị ở register 0 và 1, ghi kết quả vào register 2.

Quy tắc lệnh:
- Toán tử phải là một trong `+`, `-`, `*`, `/`.
- Hai phần tử tiếp theo là chỉ số register nguồn (số nguyên `0..47`), cả hai phải có giá trị đã được định nghĩa.
- Phần tử cuối là chỉ số register đích (số nguyên `0..47`).
- Hai giá trị nguồn được đọc **trước** khi đích bị ghi đè. Đích có thể trùng với nguồn; hai nguồn cũng có thể trùng nhau.

Ví dụ (minh họa, không dùng ID này để nộp):

```csv
id,program
example_0001,"[[""/"",0,0,1],[""-"",0,1,2],[""+"",0,2,3],[""+"",0,3,4]]"
```

(Dùng CSV writer để escape dấu ngoặc kép trong ô JSON.)

## Giới hạn chương trình

| Tham số | Giới hạn |
|---|---|
| Số register mỗi puzzle | 48, đánh chỉ số từ 0 đến 47 |
| Số lệnh mỗi chương trình | 4,096 |
| Kích thước UTF-8 mỗi ô `program` | 131,072 bytes (128 KiB) |
| Giá trị của bất kỳ register nào | Số nguyên dương không vượt quá `value_limit` của puzzle đó |

- Mọi puzzle có `value_limit` không lớn hơn $10^{18}$.
- Sample submission dùng tối đa 2.873 lệnh cho một puzzle.

## Mốc thời gian (UTC)

- **2026-11-18**: Bắt đầu.
- **2027-01-21**: Hạn chót đăng ký tham gia (Entry Deadline) & hạn chót hợp nhất đội (Team Merger Deadline).
- **2027-01-28**: Hạn nộp bài cuối cùng (Final Submission Deadline).

(Tất cả deadline là 11:59 PM UTC ngày tương ứng, trừ khi có ghi chú khác.)

## Giải thưởng

- Hạng 1: $12,000
- Hạng 2: $10,000
- Hạng 3: $10,000
- Hạng 4: $8,000
- **Rudolph Prize** ($10,000): trao cho đội giữ hạng 1 trên leaderboard lâu nhất trong giai đoạn 2026-11-18 00:00 AM UTC đến 2027-01-28 11:59 PM UTC.

Người thắng giải cần đăng bản write-up chi tiết về lời giải trên forum cuộc thi trong vòng 14 ngày sau khi cuộc thi kết thúc.
