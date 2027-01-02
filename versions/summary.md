# Tóm tắt hướng làm các version (Santa 2026 - The Elf Calculator)

## Bối cảnh bài toán (tóm tắt nhanh)
- 1.000 puzzle tính điểm (`scored_0001`..`scored_1000`), mỗi puzzle có `starting_values`, `targets` (tăng dần), `value_limit` (<= 10^18), 48 register.
- Máy tính 48 register (0..47), khởi tạo bằng `starting_values`, còn lại undefined.
- Lệnh: `[op, i, j, d]` với `op` in `{"+","-","*","/"}`; đọc `i,j` rồi ghi kết quả vào `d`.
- Ràng buộc: nguồn phải defined; kết quả là số nguyên dương; `a-b` chỉ hợp lệ khi `a>b`; `a/b` phải chia đúng; mọi giá trị <= `value_limit`.
- Mục tiêu: mọi target phải xuất hiện ít nhất một lần trong bất kỳ register nào tại một thời điểm nào đó.
- Điểm = tổng số lệnh trên 1000 puzzle (**thấp hơn tốt hơn**). Không có partial credit; chương trình sai là bị reject.

## Dữ liệu quan sát được (từ `puzzles.csv` / sample)
- Scored: 1000 puzzle, số target trung bình ~26.9 (min 1, max 32), số starting values trung bình ~3.5.
- Target rất lớn (tới ~10^15 trong scored_0001, và tối đa lên gần 10^18 ở một số puzzle), `value_limit` cũng có thể tới ~10^18.
- `sample_submission.csv` baseline: **total 1,490,379** lệnh (mean 1490.38/puzzle, min 3, max 2873).

## Version log

### v1 - Baseline + Dead-Code Elimination (đã nộp)
- **Ý tưởng:** dùng `sample_submission.csv` làm lời giải nền (đảm bảo hợp lệ 100%), sau đó tối ưu bằng phân tích sống/chết ngược (backward liveness / DCE) để loại lệnh không cần thiết.
- **Cách làm:**
  - Mô phỏng chương trình xuôi để xác định lệnh nào lần đầu tiên tạo ra một target (first-cover).
  - Duyệt ngược: giữ lại lệnh nếu nó first-cover target hoặc ghi ra register mà lệnh cần thiết phía sau sẽ đọc.
  - Lặp DCE đến điểm bất động; nếu kết quả không hợp lệ thì fallback về chương trình gốc.
- **Kết quả:**
  - Total trước (sample): `1,490,379`
  - Total sau (v1): `1,490,376`
  - Tiết kiệm: `3` lệnh (0.0002%), cải thiện ở 3/1000 puzzle, 0 lỗi.
  - File: `submissions/submission_v1.csv`
  - Script: `src/v1_solve.py`
  - Submission Kaggle: đã nộp thành công với message `v1: sample baseline + dead-code elimination (total 1490376)`.
- **Nhận xét:** sample gần như không có dead code. Muốn giảm điểm thực sự phải *tổng hợp lại chương trình* (synthesis) chứ không chỉ tối ưu hậu xử lý.

### v2 - Horner synthesis (greedy base) + DCE (đã nộp)
- **Ý tưởng:** tự tổng hợp chương trình cho từng target bằng khai triển Horner theo cơ số (base), thay vì dựa vào sample.
- **Cách làm:**
  - Giữ `starting_values` ở các register ban đầu; dành register scratch cho tính toán.
  - Đảm bảo có hằng số `1` (tạo bằng `v / v`).
  - Với mỗi target (xét tăng dần, bỏ qua target đã có sẵn):
    1. Thử ghép 1 phép từ các giá trị đang có.
    2. Nếu không được, chọn base tốt (heuristic theo chi phí ước lượng) trong tập {2,3,4,5,6,8,10,16,100,256,1000,1024,...} và các starting values.
    3. Dựng target theo Horner: `T = (((d_k*B + d_{k-1})*B + ...)*B + d_0)`, các chữ số dựng đệ quy (base 2 cho chữ số nhỏ).
  - Áp dụng DCE hậu xử lý.
  - Nếu solver lỗi hoặc tệ hơn baseline trên puzzle nào thì fallback về v1 baseline cho puzzle đó.
- **Kết quả (trên 1000 puzzle scored, chạy local):**
  - Total v1 baseline: `1,490,376`
  - Total v2: `537,696`
  - Tiết kiệm: `952,680` (**63.9221%**)
  - Puzzle cải thiện: `999/1000` (1 puzzle giữ baseline), `0` fallback lỗi, `0` invalid.
  - Thời gian chạy: ~29s local.
  - File: `submissions/submission_v2.csv`
  - Script: `src/v2_solve.py`, `src/run_v2.py`
  - Submission Kaggle: đã nộp (`v2: Horner synthesis greedy base + DCE (total 537696)`).
- **Nhận xét:** Horner cơ số tự chọn cho cải thiện rất lớn so với sample. Còn dư địa: chọn base tốt hơn, chia sẻ intermediate giữa nhiều target, decomposition `a*b+c`, tối ưu thứ tự dựng target.

### v3 - Horner + quotient/remainder decomposition + 2-op direct (đã nộp)
- **Ý tưởng:** mở rộng v2 bằng cách thử nhiều dạng phân tích hơn cho mỗi target, tận dụng các giá trị đã có trong register (starting values + intermediate/target đã dựng).
- **Cách làm:**
  - Giữ khung v2 (Horner + DCE + fallback về v2 baseline).
  - Khi dựng target `T`:
    1. Nếu có sẵn / ghép 1 phép trực tiếp -> dùng luôn.
    2. Thử dạng trực tiếp `a*b + c` / `a*b - c` với `a,b,c` là giá trị đã có.
    3. Chọn kế hoạch rẻ nhất giữa:
       - Horner base `B` (mở rộng tập base: gồm hằng số nhỏ + starting values + giá trị hiện có trong register).
       - Quotient-remainder: `T = q*B + r` (hoặc `q*B - r` khi an toàn với `value_limit`), trong đó `q,r` có thể được dựng đệ quy.
  - Ước lượng chi phí thô (bit-length / tồn tại trong register / chi phí base) để chọn plan.
  - So sánh với `submission_v2.csv` theo từng puzzle, giữ lời giải tốt hơn.
- **Kết quả (trên 1000 puzzle scored, chạy local):**
  - Total v2 baseline: `537,696`
  - Total v3: `512,534`
  - Tiết kiệm thêm: `25,162` (**4.6796%** so với v2)
  - Puzzle cải thiện: `428/1000`, giữ baseline v2: `559`, fallback lỗi: `0`, invalid: `0`
  - Thời gian chạy: ~271s local.
  - File: `submissions/submission_v3.csv`
  - Script: `src/v3_solve.py`, `src/run_v3.py`
  - Submission Kaggle: đã nộp (`v3: Horner + quotrem + direct a*b+c decomposition (total 512534)`).
- **Nhận xét:** Cải thiện rõ rệt ở các puzzle mà target có thể ghép từ tích/thương+cộng-trừ của giá trị đã có.

### v4 - Multi-order search (asc/desc) trên solver v3 (đã nộp)
- **Ý tưởng:** cùng một solver nhưng thứ tự dựng target khác nhau sẽ tạo intermediate khác nhau; thử nhiều thứ tự và giữ kết quả tốt nhất cho từng puzzle.
- **Cách làm:**
  - Dùng solver v3 (Horner + quotrem + direct decomposition).
  - Chạy với 2 thứ tự target: `asc` (tăng dần) và `desc` (giảm dần).
  - Với mỗi puzzle, chọn chương trình ngắn nhất trong các kết quả hợp lệ; fallback baseline v3 nếu không tốt hơn.
  - Áp dụng DCE hậu xử lý, validate đầy đủ.
- **Kết quả (trên 1000 puzzle scored, chạy local):**
  - Total v3 baseline: `512,534`
  - Total v4: `494,057`
  - Tiết kiệm thêm: `18,477` (**3.6050%** so với v3)
  - Puzzle cải thiện: `411/1000`, giữ baseline v3: `589`, fallback lỗi: `0`, invalid: `0`
  - Thời gian chạy: ~622s local (2 order x 1000 puzzle).
  - File: `submissions/submission_v4.csv`
  - Script: `src/v4_solve.py`, `src/run_v4.py`
  - Submission Kaggle: đã nộp (`v4: multi-order (asc/desc) + v3 solver (total 494057)`).
- **Nhận xét:** Multi-order cho gain ổn định mà rủi ro thấp.

### v5 - Thử thêm order `short` (không cải thiện)
- **Ý tưởng:** mở rộng v4 bằng thêm thứ tự dựng target theo `bit_length` (`short`) để xem có tạo intermediate tốt hơn không.
- **Cách làm:**
  - Dùng lại solver v4/v3.
  - Chạy 3 thứ tự: `asc`, `desc`, `short`; chọn best theo puzzle, baseline là v4.
- **Kết quả (trên 1000 puzzle scored, chạy local):**
  - Total v4 baseline: `494,057`
  - Total v5: `494,057`
  - Tiết kiệm thêm: `0` (0.0000%)
  - Puzzle cải thiện: `0/1000`
  - Thời gian chạy: ~1138s local.
  - File: `submissions/submission_v5.csv` (giống baseline)
  - Script: `src/v5_solve.py`, `src/run_v5.py`
  - Submission Kaggle: **không nộp** (không có cải thiện so với v4).
- **Nhận xét:** Thứ tự `short` không mang thêm gain trên baseline đã gồm `asc/desc`.

### v6 - Giữ target/intermediate để tái sử dụng (đã nộp)
- **Ý tưởng:** khi một target được dựng xong, giữ giá trị đó trong register (soft-keep) để các target sau có thể dùng làm base/operand, thay vì bị ghi đè sớm.
- **Cách làm:**
  - Dựa trên solver v4.
  - Thêm `soft_keep` cho register chứa target đã sinh; `get_scratch()` ưu tiên ghi đè register không giữ giá trị hữu ích.
  - Vẫn thử 2 thứ tự `asc/desc`, DCE + validate + fallback baseline v4.
- **Kết quả (trên 1000 puzzle scored, chạy local):**
  - Total v4 baseline: `494,057`
  - Total v6: `490,945`
  - Tiết kiệm thêm: `3,112` (**0.6299%** so với v4)
  - Puzzle cải thiện: `99/1000`, giữ baseline v4: `901`, fallback lỗi: `0`, invalid: `0`
  - Thời gian chạy: ~1171s local.
  - File: `submissions/submission_v6.csv`
  - Script: `src/v6_solve.py`, `src/run_v6.py`
  - Submission Kaggle: đã nộp (`v6: keep target intermediates reusable + multi-order (total 490945)`).
- **Nhận xét:** Gain nhỏ nhưng ổn định, xác nhận việc tái sử dụng target/intermediate có ích.

### v7 - Thử order `easy` (không cải thiện)
- **Ý tưởng:** dựng các target "dễ" trước (ước lượng cost thấp) để tạo intermediate có thể tái dùng cho target khó.
- **Cách làm:**
  - Dựa trên v6.
  - Thêm order `easy` (sort theo `estimate_val_cost` rồi giá trị), chạy `asc/desc/easy`, baseline v6.
- **Kết quả (trên 1000 puzzle scored, chạy local):**
  - Total v6 baseline: `490,945`
  - Total v7: `490,945`
  - Tiết kiệm thêm: `0` (0.0000%)
  - Puzzle cải thiện: `0/1000`
  - Thời gian chạy: ~3167s local.
  - Script: `src/v7_solve.py`, `src/run_v7.py`
  - Submission Kaggle: **không nộp** (không cải thiện).
- **Nhận xét:** Ưu tiên target dễ trước không giúp thêm trên chiến lược hiện tại.

### v8 - Derived-base quotient/remainder search (đã nộp)
- **Ý tưởng:** ngoài base cố định/giá trị hiện có, thử các base suy ra từ giá trị hiện có `v`: `b = floor(T/v)` hoặc `b = floor(T/v)+1` để `q = floor(T/b)` gần `v` (rẻ khi `v` đã có).
- **Cách làm:**
  - Dựa trên v6.
  - Khi chọn plan cho target `T`, ngoài Horner/quotrem trên base candidates hiện có, thử thêm các base `T//v`, `T//v+1` (v là giá trị đang có trong register).
  - Vẫn dùng cost estimate thô + DCE + validate + fallback baseline v6; thử 2 order `asc/desc`.
- **Kết quả (trên 1000 puzzle scored, chạy local):**
  - Total v6 baseline: `490,945`
  - Total v8: `490,582`
  - Tiết kiệm thêm: `363` (**0.0739%** so với v6)
  - Puzzle cải thiện: `33/1000`, giữ baseline v6: `967`, fallback lỗi: `0`, invalid: `0`
  - Thời gian chạy: ~3804s local (lâu hơn do tăng số base candidate).
  - File: `submissions/submission_v8.csv`
  - Script: `src/v8_solve.py`, `src/run_v8.py`
  - Submission Kaggle: đã nộp (`v8: derived-base quotrem search (total 490582)`).
- **Nhận xét:** Gain nhỏ nhưng có thật.

### v9 - Kaggle compute run + merge với v8 (đã nộp)
- **Ý tưởng:** chuyển compute sang Kaggle theo quy định mới; chạy solver v8 + bổ sung base candidate từ GCD target trên Kaggle, sau đó merge với v8 để giữ best-per-puzzle.
- **Cách làm:**
  - Đóng gói solver thành Kaggle kernel script (`kaggle_kernels/v9/v9_solver.py`, `kernel-metadata.json`).
  - Thêm base candidate từ GCD toàn bộ target còn lại / GCD cặp target.
  - Chạy trên Kaggle kernel (CPU, no internet, competition data `santa-2026`).
  - Kernel versions:
    - v1: lỗi đường dẫn dữ liệu.
    - v2: lỗi đường dẫn dữ liệu.
    - v3: auto-detect `DATA_DIR` trong `/kaggle/input` → chạy thành công.
  - Tải output Kaggle (`kaggle_kernels/v9_out/submission.csv`), validate + DCE, merge best-per-puzzle với `submission_v8.csv`.
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v9-solver
- **Kết quả:**
  - Kaggle kernel v3 (fresh solve từ sample baseline): `539,366`
  - v8 baseline: `490,582`
  - v9 merge (best v8 + v9k): `489,951`
  - Tiết kiệm thêm: `631` (**0.1285%** so với v8; giảm **67.12%** so với sample `1,490,379`)
  - Puzzle v9k tốt hơn v8: `28/1000`
  - File: `submissions/submission_v9.csv`
  - Submission Kaggle: đã nộp (`v9: kaggle-run v8-solver + GCD bases merged with v8 (total 489951)`).
- **Nhận xét:** v9 hoàn tất quy trình chạy trên Kaggle nhưng gain còn nhỏ (vì thuật toán lõi vẫn gần v8).

### v10 - Kaggle rerun (không cải thiện)
- **Ý tưởng:** chạy lại trên Kaggle với cùng lõi v9 (GCD bases + multi-order) để xác nhận/kiếm thêm gain.
- **Cách làm:**
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v10-solver (v1, COMPLETE)
  - Merge output với v9 best.
- **Kết quả:**
  - Kaggle kernel output: `539,366` (giống v9 kernel)
  - Merge với v9 best (`489,951`): `489,951` (**0 puzzle cải thiện**)
  - File: `submissions/submission_v10.csv` (không tốt hơn v9)
  - Submission Kaggle: đã nộp (`v10: kaggle rerun merged with best (no improvement, total 489951)`).
  - GitHub: push sau khi submit.

### v11 - Pure v4 baseline trên Kaggle + merge (đã nộp)
- **Ý tưởng:** quay lại baseline pure mạnh (`v4` = Horner + 1-op + 2-op, `asc/desc`, không fallback oracle) và chạy trên Kaggle để có kết quả pure đáng tin hơn; sau đó merge với best.
- **Cách làm:**
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v11-solver (v1, COMPLETE)
  - Solver: `v4` logic (`src/v11_solve.py`, `kaggle_kernels/v11/`), 2 order `asc/desc`, DCE, validate.
  - Merge output với v9 best.
- **Kết quả:**
  - Kaggle kernel pure fresh (từ sample baseline): `516,404` (tốt hơn v2 fresh `537,696` và v9 kernel fresh `539,366`)
  - Merge với v9 best (`489,951`): `489,951` (**0 puzzle cải thiện**)
  - File: `submissions/submission_v11.csv`
  - Submission Kaggle: đã nộp (`v11: pure v4-based solver on Kaggle merged with best (no improvement, total 489951)`).
  - GitHub: push sau khi submit.
- **Nhận xét:** pure baseline v4 tốt hơn các pure run trước, nhưng oracle-merge v9 vẫn không bị vượt.

### v12 - Dynamic order (pure + merge) (đã nộp)
- **Ý tưởng:** thử order động thật sự (không trùng asc như v5/v7) để tạo intermediate khác nhau: chọn target kế tiếp theo chi phí ước lượng thấp/cao tại trạng thái hiện tại.
- **Cách làm:**
  - Dựa trên v4 solver (`src/v12_solve.py`, `kaggle_kernels/v12/`).
  - Chạy 4 order trên Kaggle: `asc`, `desc`, `dynamic_cheap`, `dynamic_expensive`; chọn best-per-puzzle.
  - Merge output với v9 best.
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v12-solver (v1, COMPLETE)
- **Kết quả:**
  - Kaggle kernel pure fresh (từ sample baseline): `496,459` (tốt hơn v11 fresh `516,404`)
  - Merge với v9 best (`489,951`): **`481,429`** (giảm thêm `8,522`, **1.74%** so với v9; `295/1000` puzzle cải thiện)
  - File: `submissions/submission_v12.csv`
  - Submission Kaggle: đã nộp (`v12: v4+dynamic orders on Kaggle merged with best (total 481429)`).
  - GitHub: push sau khi submit.
- **Nhận xét:** đây là cải thiện thực sự sau chuỗi v10/v11 (do thêm order động thật sự). Vẫn chưa phải đột phá tới ~100k.

### v15 - Thêm order mod/revmod (pure + merge) (đã nộp)
- **Ý tưởng:** bổ sung order thật sự khác (theo modulo của starting value lớn nhất) để thay đổi intermediate sinh ra.
- **Cách làm:**
  - Dựa trên v12 solver (`src/v15_solve.py`, `kaggle_kernels/v15/`).
  - Chạy 6 order trên Kaggle: `asc`, `desc`, `dynamic_cheap`, `dynamic_expensive`, `mod`, `revmod`; chọn best-per-puzzle.
  - Merge output với v12 best.
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v15-solver (v1, COMPLETE)
- **Kết quả:**
  - Kaggle kernel pure fresh (từ sample baseline): `482,374` (tốt hơn v12 fresh `496,459`)
  - Merge với v12 best (`481,429`): **`472,595`** (giảm thêm `8,834`, **1.83%** so với v12; `268/1000` puzzle cải thiện)
  - File: `submissions/submission_v15.csv`
  - Submission Kaggle: đã nộp (`v15: v12+mod orders on Kaggle merged with best (total 472595)`).
  - GitHub: push sau khi submit.
- **Nhận xét:** order có ý nghĩa (khác asc thật sự) tiếp tục cho gain khi kết hợp merge/pure multi-order. Vẫn còn xa ~100k; cần bước thuật toán lõi (real-cost đúng, base sweep, beam ngược).
- **Nhận xét:** xác nhận giới hạn của thuật toán hiện tại; cần đổi lõi (shared-basis/global planner).

## Hướng phát triển tiếp theo

### v2 - Tổng hợp target bằng dựng hằng số + decomposition (ưu tiên cao)
- Mục tiêu: thay chương trình mẫu bằng chương trình tự sinh tốt hơn.
- Hướng tiếp cận:
  1. Dựng `1` nhanh: `x / x -> 1` (1 lệnh) từ bất kỳ starting value `x`.
  2. Dựng các hằng số nhỏ hữu ích (`2,3,...`) và/hoặc dùng starting values sẵn có.
  3. Với mỗi target `T`, thử các cách biểu diễn ngắn:
     - **Binary / double-and-add**: xây theo bit (nhân 2 + cộng bit), chi phí ~ O(log2(T)).
     - **Horner theo cơ số B**: `T = (((d_k*B + d_{k-1})*B + ...)*B + d_0)`, chọn `B` (2, power-of-two, hoặc giá trị có sẵn) để giảm số bước.
     - **Phân tích nhân/cộng**: tìm `T = a*b (+/- c)` với `a,b,c` là giá trị đã có hoặc dễ dựng.
  4. Chọn biểu diễn có số lệnh ít nhất; cập nhật tập giá trị đang có trong register.
- Cần có bộ đánh giá trên `practice_puzzles.csv` (có `lower_bound`, `family`, `design_tier`) để so sánh.

### v3 - Tối ưu đa target (chia sẻ biểu thức con)
- Các target trong cùng puzzle có thể chia sẻ trung gian (ví dụ cùng nhân tử, cùng prefix Horner, cùng giá trị lớn).
- Hướng tiếp cận:
  - Sắp xếp thứ tự dựng target (không bắt buộc theo thứ tự list) để tận dụng giá trị đã tạo.
  - Heuristic chọn "anchor/base" chung cho cả puzzle.
  - Dùng beam search nhỏ để chọn chuỗi dựng có tổng chi phí thấp.
  - Tận dụng 48 register: giữ lại các intermediate "đắt nhưng dùng lại nhiều".

### v4 - Tìm kiếm cục bộ / tái tổng hợp từng đoạn
- Lấy lời giải v2/v3, cắt theo cửa sổ và thử tái tổng hợp đoạn với chi phí thấp hơn.
- Peephole nâng cao: nhận dạng mẫu (nhân liên tiếp, cộng lặp, dựng hằng số) và thay bằng chuỗi ngắn hơn.
- Thử depth-limited search (depth 2-4) cho các target/giá trị trung gian nhỏ.

### v5 - Solver theo họ puzzle (family-specific) + chạy trên Kaggle nếu cần
- `practice_puzzles.csv` có `family` (`independent`, `shared`, `multiplicative`, `mixed`, `tiny`) và `design_tier`.
- Phân tích pattern theo family để chọn chiến lược:
  - `multiplicative`: ưu tiên phân tích nhân/chia.
  - `shared`: ưu tiên chia sẻ intermediate.
  - `independent`: tối ưu từng target độc lập.
- Nếu cần chạy thử nghiệm nặng (search lớn), đóng gói notebook/script và chạy trên Kaggle (theo yêu cầu "nếu train thì dùng kaggle").

## Cấu trúc code hiện tại
- `src/v1_solve.py`: mô phỏng chương trình, DCE, tạo `submissions/submission_v1.csv`.
- `src/v2_solve.py`: solver tổng hợp Horner (greedy base) cho từng puzzle.
- `src/run_v2.py`: chạy v2 trên toàn bộ scored puzzles, validate, fallback baseline, tạo `submissions/submission_v2.csv`.
- `src/v3_solve.py`: solver v3 (Horner + quotient/remainder + direct `a*b+c` decomposition).
- `src/run_v3.py`: chạy v3, so sánh với `submission_v2.csv`, fallback baseline, tạo `submissions/submission_v3.csv`.
- `src/v4_solve.py`: solver v4 (v3 + tham số thứ tự dựng target).
- `src/run_v4.py`: chạy v4 với nhiều thứ tự (`asc/desc`), chọn best theo puzzle, tạo `submissions/submission_v4.csv`.
- `src/v5_solve.py`: solver v5 (giống v4, dùng cho thử nghiệm order).
- `src/run_v5.py`: chạy v5 với nhiều thứ tự (`asc/desc/short`), baseline v4.
- `src/v6_solve.py`: solver v6 (v4 + soft-keep target/intermediate registers).
- `src/run_v6.py`: chạy v6 (asc/desc), baseline v4.
- `src/v7_solve.py`: solver v7 (v6 + order `easy`).
- `src/run_v7.py`: chạy v7 (`asc/desc/easy`), baseline v6.
- `src/v8_solve.py`: solver v8 (v6 + derived-base quotrem candidates).
- `src/run_v8.py`: chạy v8 (`asc/desc`), baseline v6.
- `src/v9_solve.py`: solver v9 (v8 + GCD-based base candidates, dùng cho Kaggle).
- `src/run_v9.py`: runner local cho v9.
- `kaggle_kernels/v9/`: Kaggle kernel script + metadata cho v9.
- `kaggle_kernels/v10/`: Kaggle kernel v10.
- `src/v11_solve.py`: v11 solver (v4 pure baseline, asc/desc).
- `src/run_v11.py`: runner v11.
- `kaggle_kernels/v11/`: Kaggle kernel v11.
- `src/v12_solve.py`: v12 solver (v4 + dynamic order).
- `kaggle_kernels/v12/`: Kaggle kernel v12.
- `src/v15_solve.py`: v15 solver (v12 + mod/revmod orders).
- `kaggle_kernels/v15/`: Kaggle kernel v15.
- `data/`: dữ liệu tải từ Kaggle (`puzzles.csv`, `practice_puzzles.csv`, `sample_submission.csv`) (không commit).
- `submissions/`: file nộp (`submission_v1.csv`..`) (không commit).
- `versions/summary.md`: file này.

## Ghi chú kỹ thuật quan trọng cho version sau
- **Quy định mới:** từ v9 trở đi, nếu cần chạy compute/train/search nặng thì chạy trên **Kaggle** (notebook/kernel), không chỉ chạy local.
- **Quy định workflow:** chỉ **push GitHub sau khi version đã submit xong**.
- Luôn validate bằng simulator trước khi ghi submission (kiểm tra: index hợp lệ, nguồn defined, luật `-`/`/`, `value_limit`, phủ đủ mọi target).
- Không được để giá trị trung gian vượt `value_limit` dù kết quả cuối có nhỏ hơn.
- Dùng CSV writer/`json.dumps` chuẩn để escape JSON trong ô CSV.
- Khi so sánh version, báo cáo: tổng điểm, số puzzle cải thiện, worst-case bước/puzzle, và có/không lỗi.


### v16 - Th?m order q_asc/q_desc (pure + merge) (?? n?p)
- **? t??ng:** th?m order theo quotient bucket `t // max(starting_values)` ?? nh?m target theo t?ng chia.
- **C?ch l?m:**
  - D?a tr?n v15 solver (`src/v16_solve.py`, `kaggle_kernels/v16/`).
  - Ch?y 8 order tr?n Kaggle: `asc, desc, dynamic_cheap, dynamic_expensive, mod, revmod, q_asc, q_desc`; merge v?i v15 best.
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v16-solver (v1, COMPLETE)
- **K?t qu?:**
  - Kaggle kernel pure fresh: `482,364`
  - Merge v?i v15 best (`472,595`): **`472,588`** (gi?m th?m `7`; `5/1000` puzzle c?i thi?n)
  - File: `submissions/submission_v16.csv`
  - Submission Kaggle: ?? n?p (`v16: v15+q orders on Kaggle merged with best (total 472588)`).
  - GitHub: push sau khi submit.
- **Nh?n x?t:** gain r?t nh?; multi-order ?ang b?o h?a. C?n chuy?n sang c?i ti?n l?i th?t s?.


### v17 - G?p nhi?u c?i ti?n (multi-order + base sweep) (?? n?p)
- **? t??ng:** g?p nhi?u h??ng c?i ti?n trong m?t version: ?a order th?t s? + qu?t preferred base per-puzzle (theo plan b??c 2+3).
- **C?ch l?m:**
  - D?a tr?n l?i pure v4 (`src/v17_solve.py`, `kaggle_kernels/v17/`).
  - 6 order: `asc, desc, dynamic_cheap, dynamic_expensive, mod, revmod`.
  - Base sweep per-puzzle: th? ~15 preferred base (starting values, GCD targets, base suy ra t? c?n b?c k c?a max target, base nh?/ph? bi?n) v?i `asc/desc`.
  - Merge best-per-puzzle t? m?i chi?n l??c.
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v17-solver (v1, COMPLETE)
- **K?t qu?:**
  - Kaggle kernel pure fresh: `478,876`
  - Merge v?i v16 best (`472,588`): **`470,488`** (gi?m th?m `2,100`, **0.44%**; `117/1000` puzzle c?i thi?n) ? **best m?i**.
  - File: `submissions/submission_v17.csv`
  - Submission Kaggle: ?? n?p (`v17: multi-order + base sweep on Kaggle merged with best (total 470488)`).
  - GitHub: push sau khi submit.
- **Nh?n x?t:** c?i thi?n c? th?t nh? g?p nhi?u chi?n l??c; v?n ch?a ph?i ??t ph? t?i ~100k. C?c b??c c?n l?i c?n l?m s?u h?n: real-cost selection ??ng (kh?ng ?? quy n?), beam search ng??c, v? planner chia s? basis to?n puzzle.


### v18 - G?p real-cost + reverse-beam + multi-order + base sweep (?? n?p)
- **? t??ng:** g?p c?c c?i ti?n l?i trong 1 version: real-cost selection s?ch (snapshot/restore, kh?ng ?? quy nhi?m), ?ng vi?n ph?n r? ng??c ki?u beam (q*b?r t? existing values) + horner/quotrem, ?a order, base sweep.
- **C?ch l?m:**
  - D?a tr?n l?i pure v4 (`src/v18_solve.py`, `kaggle_kernels/v18/`).
  - Real-cost: ??nh gi? top plan ?ng vi?n b?ng chi ph? th?c t? tr?n snapshot; ch?n l?ng (`_eval_depth`) ?? tr?nh n?.
  - ?ng vi?n reverse-beam: th?m plan `quotrem/quotrem_sub` t? c?c base/factor hi?n c? (g?n sqrt(target)), c?t beam b?ng heuristic r?i ch?n b?ng real-cost.
  - 6 order: `asc, desc, dynamic_cheap, dynamic_expensive, mod, revmod`; base sweep 6 base/puzzle (`asc/desc`); gi?i h?n 25s/puzzle.
  - Kernel v1 qu? ch?m (real-cost full) => ?? push v2 t?i ?u runtime. Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v18-solver (v2, COMPLETE)
- **K?t qu?:**
  - Kaggle kernel pure fresh (v2): `416,536` (c?i thi?n m?nh so v?i v17 fresh `478,876`)
  - Merge v?i v17 best (`470,488`): **`413,515`** (gi?m th?m `56,973`, **12.11%** so v?i v17; `878/1000` puzzle c?i thi?n) ? **best m?i**.
  - File: `submissions/submission_v18.csv`
  - Submission Kaggle: ?? n?p (`v18: real-cost+reverse-beam+multi-order+base-sweep merged with v17 (total 413515)`).
  - GitHub: push sau khi submit.
- **Nh?n x?t:** ??y l? b??c nh?y l?n ??u ti?n nh? ch?n plan theo chi ph? th?c t? + ?ng vi?n ph?n r? ng??c. V?n c?n xa ~100k; c?n d? ??a: beam r?ng h?n/c? ki?m so?t th?i gian, chia s? basis/intermediate gi?a target, t?i ?u register allocation/DCE m?nh h?n.


### v19 - Shared-basis + wider beam + DCE m?nh h?n (?? n?p)
- **? t??ng:** g?p c?c h??ng c?n l?i: shared basis/intermediate gi?a target, beam r?ng h?n c? ki?m so?t th?i gian, register allocation/DCE m?nh h?n.
- **C?ch l?m:**
  - D?a tr?n v18 (`src/v19_solve.py`, `kaggle_kernels/v19/`).
  - Prebuild/protect shared bases per-puzzle; ?u ti?n plan c? th?nh ph?n ?? c? / l? target kh?c.
  - `get_scratch` tr?nh evict gi? tr? protected/target.
  - Real-cost beam r?ng h?n (??n 6, time-capped) + nhi?u order (8) + base sweep 8 base ? 3 order, gi?i h?n 35s/puzzle.
  - DCE m?nh h?n (nhi?u pass + b? recompute no-op).
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v19-solver (v1, COMPLETE)
- **K?t qu?:**
  - Kaggle kernel pure fresh: `431,925` (**t? h?n** v18 fresh `416,536` => m?t s? heuristic m?i l?m h?i pure)
  - Merge v?i v18 best (`413,515`): **`400,333`** (gi?m th?m `13,182`, **3.19%** so v?i v18; `406/1000` puzzle c?i thi?n) ? **best m?i**.
  - File: `submissions/submission_v19.csv`
  - Submission Kaggle: ?? n?p (`v19: shared-basis/wider-beam/DCE merged with v18 (total 400333)`).
  - GitHub: push sau khi submit.
- **Nh?n x?t:** pure b? h?i quy nh?ng ??ng g?p puzzle t?t khi merge. C?n t?ch/?o t?ng c?i ti?n tr?n pure ?? gi? ph?n c? l?i (shared-basis/prebuild c? th? g?y t?n register/step tr?n nhi?u puzzle).


### v20 - Global DAG planner (DP to?n c?c + emission theo liveness) (?? n?p)
- **? t??ng:** ??t ph? l?i: thay d?ng tham lam t?ng target b?ng planner DAG to?n puzzle. X?y value universe d?ng chung (target, quotient/remainder theo nhi?u base, hi?u/GCD c?p target, l?y th?a 2, s? nh?), ch?y DP ch?n ph?n r? cho m?i gi? tr? theo chi ph? = s? node kh?c nhau trong union DAG (intermediate d?ng chung t?nh 1 l?n), r?i emission m?i node m?t l?n theo th? t? marginal r? nh?t v?i register allocation theo liveness (pin operand, evict theo remaining-use).
- **C?ch l?m:**
  - Solver m?i (`src/v20_solve.py`, `kaggle_kernels/v20/`), kh?ng d?ng l?i greedy c? (ch? fallback sample n?u l?i/timeout).
  - Ph?n r? ?ng vi?n: quotrem theo nhi?u base (l?y th?a 2, starting values, 10^k...), d?ng b? quotrem_sub, one-op add/mul t? pool, sub t? l?y th?a 2/starting value, direct `a*b?c` cho puzzle nh?; ch?n b?ng union-cost v?i prefilter tree-cost (top-8 + t?t nh?t m?i lo?i).
  - Universe cap 20,000/puzzle; validate simulator + DCE; timeout 90s/puzzle; checkpoint m?i 25 puzzle.
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v20-solver (v1, COMPLETE, 0 fallback)
- **K?t qu?:**
  - Kaggle kernel pure fresh: **`305,547`** (so v?i v19 fresh `431,925` / v19 merged best `400,333`)
  - Merge v?i v19 best (`400,333`): **`299,724`** (gi?m th?m `100,609`, **25.13%** so v?i v19; `745/1000` puzzle c?i thi?n, `255` puzzle v19 v?n t?t h?n) ? **best m?i**.
  - File: `submissions/submission_v20.csv`
  - Submission Kaggle: ?? n?p (`v20: global DAG planner on Kaggle merged with v19 (total 299724)`).
  - GitHub: push sau khi submit.
- **Nh?n x?t:** b??c nh?y l?n nh?t t? tr??c ??n nay nh? t?i ?u chia s? intermediate to?n c?c thay v? tham lam. C?n xa ~100k; d? ??a ti?p: DP pass 2 c? discount theo union ?? ch?n, m? r?ng universe/pool ph?n r?, t?i ?u emission/DCE cho 255 puzzle v19 c?n th?ng.


### v21 - Local search tr?n DAG (t?i ?u union to?n c?c) (?? n?p)
- **? t??ng:** DP c?a v20 ch?n ph?n r? t?i ?u c?c b? t?ng gi? tr?; v21 t?i ?u tr?c ti?p m?c ti?u to?n c?c (k?ch th??c union DAG) b?ng local search tr?n choice-map: l?u th?m alternatives cho m?i gi? tr?, th? thay ph?n r? t?ng node trong union, gi? thay ??i l?m union nh? ?i.
- **C?ch l?m:**
  - D?a tr?n v20 (`src/v21_solve.py`, `kaggle_kernels/v21/`): th?m pool hi?u c?p target cho add (`T2=T1+d`), base = t?ch c?p starting values, v? sub-relaxation t?ng qu?t `v=a-b` theo th? t? gi?m d?n.
  - Local search: t?i ?a 5 sweeps qua c?c node trong union, alternatives g?m top ?ng vi?n DP (t?i 24) + ?ng vi?n tr?; m?i trial t?nh l?i union (c? ki?m tra chu tr?nh/choice thi?u); deadline 150s/puzzle cho LS, timeout t?ng 240s/puzzle.
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v21-solver (v1, COMPLETE, 0 fallback, ~3.3h)
- **K?t qu?:**
  - Kaggle kernel pure fresh: **`253,362`** (so v?i v20 fresh `305,547`, gi?m `52,185` / **17.08%**)
  - Merge v?i v20 best (`299,724`): **`252,713`** (gi?m th?m `47,011`, **15.69%** so v?i v20 merged; `865/1000` puzzle c?i thi?n) ? **best m?i**.
  - File: `submissions/submission_v21.csv`
  - Submission Kaggle: ?? n?p (`v21: DAG planner + local search on Kaggle merged with v20 (total 252713)`).
  - GitHub: push sau khi submit.
- **Nh?n x?t:** local search l? ??n b?y l?n th? hai sau DAG planner. D? ??a ti?p: LS s?u h?n (nhi?u alternatives/sweeps h?n trong ng?n s?ch th?i gian, pair-moves), m? r?ng universe/pool cho LS, v? DP l?i v?i choices ?? t?i ?u l?m ?i?m kh?i ??u.


### v22 - Multi-start local search (?? n?p)
- **? t??ng:** k?t qu? local search c?a v21 nh?y v?i th? t? duy?t node/alternatives; ch?y nhi?u l??t descent v?i th? t? kh?c nhau v? gi? union nh? nh?t ?? gi?m variance, thay v? ph? thu?c m?t th? t? duy nh?t.
- **C?ch l?m:**
  - D?a tr?n v21 (`src/v22_solve.py`, `kaggle_kernels/v22/`).
  - M?i puzzle: descent t? nhi?n (t?i ?a 8 sweeps) + t?i ?a 3 l?n kh?i ??ng l?i t? choices g?c v?i th? t? node/alternatives ???c shuffle b?ng RNG x?c ??nh theo puzzle; gi? snapshot t?t nh?t.
  - Alternatives v?n g?m ?ng vi?n DP ?? l?u (t?i ?a 24) v? ?ng vi?n tr? t?ng qu?t; m?i trial t?nh l?i union v?i ki?m tra chu tr?nh/choice thi?u.
  - Deadline LS 170s/puzzle, timeout t?ng 300s/puzzle, global time-guard ? 8h v? 9.5h, checkpoint m?i 25 puzzle (guard th?c t? kh?ng k?ch ho?t).
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v22-solver (v1, COMPLETE, 0 fallback, ~7.82h)
- **K?t qu?:**
  - Kaggle kernel pure fresh: **`252,071`** (so v?i v21 fresh `253,362`, gi?m `1,291` / **0.51%**)
  - Merge v?i v21 best (`252,713`): **`250,163`** (gi?m th?m `2,550`, **1.01%** so v?i v21 merged; `425/1000` puzzle t? kernel v22 t?t h?n) ? **best m?i**.
  - File: `submissions/submission_v22.csv`
  - Submission Kaggle: ?? n?p (`v22: multi-start local search on Kaggle merged with v21 (total 250163)`).
  - GitHub: push sau khi submit.
- **Nh?n x?t:** multi-start cho gain nh? nh?ng ?n ??nh khi merge; LS hi?n t?i ?? ti?m c?n b?o h?a v?i full-union evaluation. ??t ph? ti?p theo c?n t?ng t?c ??nh gi? trial (incremental/delta union) ho?c m? r?ng kh?ng gian ph?n r?, thay v? ch? th?m restart.


### v23 - Factorization + extended bases + cap30k (?? n?p)
- **? t??ng:** m? r?ng kh?ng gian ph?n r? b?ng th?a s? th?t c?a target: ph?n t?ch th?a s? (Miller-Rabin + Pollard) ?? ??a divisors/cofactors v?o universe v? th?m ?ng vi?n nh?n theo c?p th?a s?; ??ng th?i th?m quotrem parts c?a target theo m?i l?y th?a 2 t?i 2^40, l?y th?a 10 v? s? nguy?n t? ?97.
- **C?ch l?m:**
  - D?a tr?n v22 (`src/v23_solve.py`, `kaggle_kernels/v23/`).
  - Universe cap 20,000 ? 30,000; bases_global th?m s? nguy?n t? ?97 v? t?ch c?p starting values (t? v21).
  - Local search gi? c? ch? multi-start c?a v22 (1 l??t t? nhi?n + 3 l??t shuffle), deadline 200s/puzzle, alarm 360s, global time-guard, checkpoint m?i 25 puzzle.
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v23-solver (v1, COMPLETE, 0 fallback, ~8.34h)
- **K?t qu?:**
  - Kaggle kernel pure fresh: **`245,422`** (so v?i v22 fresh `252,071`, gi?m `6,649` / **2.64%**)
  - Merge v?i v22 best (`250,163`): **`243,411`** (gi?m th?m `6,752`, **2.70%** so v?i v22 merged; `654/1000` puzzle t? kernel v23 t?t h?n) ? **best m?i**.
  - File: `submissions/submission_v23.csv`
  - Submission Kaggle: ?? n?p (`v23: factorization + extended bases + cap30k on Kaggle merged with v22 (total 243411)`).
  - GitHub: push sau khi submit.
- **Nh?n x?t:** factorization cho gain th?t nh?ng v?a ph?i; c?c h??ng ?? th? v? lo?i b? trong chu k? v24-v30 (local staged): l?c ??c l??ng subtree cho LS, generated alternatives di?n r?ng, ILS perturb, phase-2 m? r?ng tr?n lan, inverse T?a di?n r?ng ? ??u kh?ng th?ng ???c variance c?a LS tr?n m?u nh?. C?c kernel v24-v27 v? v30 ?ang ch?y song song; v28/v29 ?ang staged ch? slot Kaggle (gi?i h?n 5 phi?n CPU).

### v24 - Best-of-up-to-8 multi-start LS (d? n?p)
- **? t??ng:** t?ng s? l?n kh?i ??ng l?i local search t? 4 (1 natural + 3 shuffle) l?n t?i ?a 8 ?? gi?m variance th? t? duy?t/alternatives.
- **C?ch l?m:**
  - D?a tr?n v23 (`src/v24_solve.py`, `kaggle_kernels/v24/`).
  - LS: 1 l??t natural + t?i ?a 7 l??t shuffle (x?c ??nh theo puzzle), gi? union nh? nh?t; c?ng c? ph?n r?/factorization nh? v23.
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v24-solver (v1, COMPLETE nh?ng ch?m time limit Kaggle ~9.5h, 162 fallback cu?i do timeout).
- **K?t qu?:**
  - Kaggle kernel pure fresh (file output): **`432,227`** (bad 0, nh?ng **162/1000** puzzle fallback do h?t th?i gian cu?i run; so v?i v23 pure `245,422` l? t? h?n v? timeout/fallback tail).
  - Merge v?i v23 best (`243,411`): **`242,007`** (gi?m `1,404`, **0.58%** so v?i v23 merged; `269/1000` puzzle c?i thi?n) ? **best m?i**.
  - File: `submissions/submission_v24_merged.csv`
  - Submission Kaggle: ?? n?p (`v24: best-of-8 multi-start LS on Kaggle merged with v23 (pure 432227 bad0 fallback162, merged 242007, +269 puzzles)`).
  - GitHub: push sau khi submit.
- **Nh?n x?t:** th?m restart LS kh?ng ?? b? cho chi ph? th?i gian (b? timeout/cu?i run); gain ??n t? ph?n puzzle ch?y xong tr??c khi timeout. C?n t?ng t?c ??nh gi? trial (delta/incremental union) ho?c gi?m budget m?i puzzle thay v? ch? t?ng restart.

### v25 - Shifted-target balanced factorization (d? n?p)
- **? t??ng:** b? sung ?ng vi?n ph?n r? c?n b?ng cho `T ? delta` (delta nh? t? base/starting values/targets) ?? m? ??m `T = (q-delta)*b + r`/c?c d?ng t??ng ???ng c? th?a s? g?n c?n b?ng h?n.
- **C?ch l?m:**
  - D?a tr?n v24 (`src/v25_solve.py`, `kaggle_kernels/v25/`).
  - Th?m shifted-target balanced factorization candidates (gi?i h?n delta/base c? ki?m so?t), gi? ph?n c?n l?i nh? v24 (multi-start LS best-of-8, factorization c? b?n).
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v25-solver (v1, COMPLETE nh?ng ch?m time limit Kaggle ~9.5h, 195 fallback cu?i do timeout).
- **K?t qu?:**
  - Kaggle kernel pure fresh (file output): **`473,475`** (bad 0, nh?ng **195/1000** puzzle fallback do h?t th?i gian cu?i run; pure t? h?n v23 do timeout tail).
  - Merge v?i v24 best (`242,007`): **`240,893`** (gi?m `1,114`, **0.46%** so v?i v24 merged; `207/1000` puzzle c?i thi?n) ? **best m?i**.
  - File: `submissions/submission_v25_merged_on_v24.csv`
  - Submission Kaggle: ?? n?p (`v25: shifted-target balanced factorization on Kaggle merged with v24 (pure 473475 bad0 fallback195, merged 240893, +207 vs v24)`).
  - GitHub: push sau khi submit.
- **Nh?n x?t:** ? t??ng factorization d?ch target c? gain nh? tr?n ph?n puzzle ch?y xong, nh?ng c?ng t?ng chi ph? v? b? timeout. H??ng ?u ti?n v?n l? gi?m th?i gian/puzzle (delta-union/incremental eval) ?? t?n d?ng h?t 1000 puzzle trong budget Kaggle.

### v26 - Quotient factorization + factor-seeded phase2 (d? n?p)
- **? t??ng:** b? sung ph?n t?ch d?ng `target = q*b + r` theo c?p (b,r) c?n b?ng ?? m? c?c ph?p nh?n/quotient t?t h?n; ??ng th?i seed phase-2 closure b?ng th?a s? target.
- **C?ch l?m:**
  - D?a tr?n v25 (`src/v26_solve.py`, `kaggle_kernels/v26/`).
  - Th?m ?ng vi?n quotient-factorization (balanced pairs) v? factor-seeded phase2 closure; gi? khung DAG+multi-start LS.
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v26-solver (v1, COMPLETE nh?ng ch?m timeout Kaggle ~9.5h, 79 fallback cu?i).
- **K?t qu?:**
  - Kaggle kernel pure fresh (file output): **`338,873`** (bad 0, **79/1000** fallback do timeout tail; pure v?n x?u v? tail fallback/kh?ng ch?y h?t).
  - Merge v?i v25 best (`240,893`): **`239,833`** (gi?m `1,060`, **0.44%** so v?i v25 merged; `223/1000` puzzle c?i thi?n) ? **best m?i**.
  - File: `submissions/submission_v26_merged.csv`
  - Submission Kaggle: ?? n?p (`v26: quotient factorization + factor-seeded phase2 on Kaggle merged with v25 (pure 338873 bad0 fallback79, merged 239833, +223 vs v25)`).
  - GitHub: push sau khi submit.
- **Nh?n x?t:** gain nh? nh?ng d??ng; timeout tail v?n l? v?n ?? ch?nh (c?n gi?m th?i gian/puzzle ?? kh?ng m?t ph?n cu?i).

### v27 - Remainder factorization pairs + alt storage (d? n?p)
- **? t??ng:** b? sung ?ng vi?n ph?n t?ch theo remainder-pairs v? t?ng ng?n s?ch/alt storage ?? m? r?ng kh?ng gian t?m ki?m.
- **C?ch l?m:**
  - D?a tr?n v26 (`src/v27_solve.py`, `kaggle_kernels/v27/`).
  - Th?m remainder factorization pairs + t?ng alt storage (36) trong khung DAG+multi-start LS.
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v27-solver (v1, COMPLETE nh?ng timeout Kaggle ~9.5h, 268 fallback cu?i).
- **K?t qu?:**
  - Kaggle kernel pure fresh (file output): **`570,701`** (bad 0, **268/1000** fallback do timeout tail).
  - Merge v?i v26 best (`239,833`): **`239,297`** (gi?m `536`, **0.22%** so v?i v26 merged; `143/1000` puzzle c?i thi?n) ? **best m?i**.
  - File: `submissions/submission_v27_merged.csv`
  - Submission Kaggle: ?? n?p (`v27: remainder factorization pairs + alt storage 36 on Kaggle merged with v26 (pure 570701 bad0 fallback268, merged 239297, +143 vs v26)`).
  - GitHub: push sau khi submit.
- **Nh?n x?t:** gain nh? v? timeout tail n?ng h?n (solver ch?m h?n). C?n ??u ti?n gi?m runtime/puzzle.

### v28 - Wider quotient/remainder + adjacent-diff factorization (d? n?p)
- **? t??ng:** m? r?ng base factorization (quotient/remainder r?ng h?n) + adjacent-diff factorization + seed/optimize tinh g?n.
- **C?ch l?m:**
  - D?a tr?n v27 (`src/v28_solve.py`, `kaggle_kernels/v28/`).
  - Th?m wider quotient/remainder factorization bases + adjacent-diff factorization + thay ??i seed LS + redundant-removal optimize.
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v28-solver (v1, COMPLETE nh?ng timeout Kaggle ~9.5h, 353 fallback cu?i).
- **K?t qu?:**
  - Kaggle kernel pure fresh (file output): **`680,522`** (bad 0, **353/1000** fallback do timeout tail).
  - Merge v?i v27 best (`239,297`): **`238,903`** (gi?m `394`, **0.16%**; `94/1000` puzzle c?i thi?n) ? **best m?i**.
  - File: `submissions/submission_v28_merged.csv`
  - Submission Kaggle: ?? n?p (`v28: wider quotient/remainder+adjacent-diff factorization on Kaggle merged with v27 (pure 680522 bad0 fallback353, merged 238903, +94 vs v27)`).
  - GitHub: push sau khi submit.
- **Nh?n x?t:** gain r?t nh?; timeout tail r?t l?n. Bi?n th? n?ng h?n l?m gi?m s? puzzle ch?y xong.

### v29 - Adjacent-sum factorization + phase1 75% + LS restarts 10 (d? n?p)
- **? t??ng:** b? sung adjacent-sum factorization v? t?ng budget LS (phase1 75%, restarts 10).
- **C?ch l?m:**
  - D?a tr?n v28 (`src/v29_solve.py`, `kaggle_kernels/v29/`).
  - Th?m adjacent-sum factorization; t?ng phase1 l?n 75% budget v? 10 restarts LS.
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v29-solver (v1, COMPLETE nh?ng timeout Kaggle ~9.5h, 395 fallback cu?i).
- **K?t qu?:**
  - Kaggle kernel pure fresh (file output): **`732,869`** (bad 0, **395/1000** fallback do timeout tail).
  - Merge v?i v28 best (`238,903`): **`238,722`** (gi?m `181`, **0.08%**; `44/1000` puzzle c?i thi?n) ? **best m?i**.
  - File: `submissions/submission_v29_merged.csv`
  - Submission Kaggle: ?? n?p (`v29: adjacent-sum factorization + phase1 75% + LS restarts 10 on Kaggle merged with v28 (pure 732869 bad0 fallback395, merged 238722, +44 vs v28)`).
  - GitHub: push sau khi submit.
- **Nh?n x?t:** gain r?t nh?, timeout t?ng. T?ng restart/budget LS khi runtime ?? ch?m l? ph?n t?c.

### v30 - LS sweeps 12 + alt48 + eval top10 (d? n?p)
- **? t??ng:** t?ng ?? s?u/r?ng local search (nhi?u sweeps h?n, nhi?u alternatives h?n, ??nh gi? top10).
- **C?ch l?m:**
  - D?a tr?n v29 (`src/v30_solve.py`, `kaggle_kernels/v30/`).
  - LS sweeps 12 + alt48 + eval top10 (??ng th?i gi? khung factorization/union DAG).
  - Kernel: https://www.kaggle.com/code/lhngphngchi/santa-2026-v30-solver (v1, COMPLETE nh?ng timeout Kaggle ~9.5h, 478 fallback cu?i).
- **K?t qu?:**
  - Kaggle kernel pure fresh (file output): **`829,787`** (bad 0, **478/1000** fallback do timeout tail).
  - Merge v?i v29 best (`238,722`): **`238,547`** (gi?m `175`, **0.07%**; `54/1000` puzzle c?i thi?n) ? **best m?i**.
  - File: `submissions/submission_v30_merged.csv`
  - Submission Kaggle: ?? n?p (`v30: LS sweeps 12 + alt48 + eval top10 on Kaggle merged with v29 (pure 829787 bad0 fallback478, merged 238547, +54 vs v29)`).
  - GitHub: push sau khi submit.
- **Nh?n x?t:** gain r?t nh?, timeout nghi?m tr?ng nh?t (478 fallback). X?c nh?n r?: c?c bi?n th? "n?ng h?n" ?ang gi?m t?ng ?i?m v? kh?ng k?p ch?y h?t 1000 puzzle.
- **Ghi chú thêm (v30 fix format):** file merge gốc `submission_v30_merged.csv` bị Kaggle `SubmissionStatus.ERROR` do CSV dùng Python repr (single-quote). Đã convert bằng `ast.literal_eval` + `json.dumps(..., separators=(',',':'))` thành `submissions/submission_v30_merged_valid.csv` / `submission_v30_merged_fixed.csv`, resubmit và Kaggle `COMPLETE` public score **238,547**.

### v31 - Fast inline DP + strict wall-clock budget (đã nộp)
- **Ý tưởng:** giữ nguyên không gian ứng viên v30 nhưng thay DP bằng vòng inline nhanh hơn; siết budget wall-clock cứng để tránh timeout 9.5h.
- **Cách làm:** `src/v31_solve.py`, `kaggle_kernels/v31/`; fast inline DP; sửa bug cost trùng operand ở `quotrem/quotrem_sub`; cap alt 32; deadline check mỗi 16 trial; budget `TOTAL_BUDGET=22000s`, `EMERGENCY_SKIP=29500s`, `MAX_SHARE=28s`, alarm 45-120s.
- **Kết quả:**
  - Kaggle kernel pure fresh: **`244,990`** (`TOTAL_OLD 1490376 TOTAL_NEW 244990 SAVED 1245386 FALLBACKS 0`, elapsed ~21281s / 5.91h) — 0 fallback.
  - Merge với v33 best (`234,658`): **`234,497`** (giảm `161`, **0.07%**; `43/1000` puzzle cải thiện) → **best mới**.
  - File: `submissions/submission_v31_merged.csv`
  - Submission Kaggle: `SubmissionStatus.COMPLETE`, public score **234,497** (`v31: fast inline DP + strict wall-clock budget, pure 244990 fallback0 5.91h, merged with v33-best(234658) => 234497 (-161, +43 puzzles)`).
  - GitHub: push kèm cập nhật summary.
- **Nhận xét:** phiên bản an toàn/nhanh (cap 30k) cho pure yếu hơn v33/v34 nhưng vẫn không timeout và đóng góp thêm một ít puzzle khi merge.

### v32 - v31 + universe cap 60k (đã nộp)
- **Ý tưởng:** tăng `universe_cap` 30k→60k (thử nghiệm local cho DP union tốt hơn ở một số puzzle) nhưng giữ budget wall-clock an toàn.
- **Cách làm:** `src/v32_solve.py`, `kaggle_kernels/v32/`; cap 60k; budget `TOTAL_BUDGET=23000s`, `EMERGENCY_SKIP=30000s`, `MAX_SHARE=30s`, alarm 60-150s.
- **Kết quả:**
  - Kaggle kernel pure fresh: **`242,312`** (`TOTAL_OLD 1490376 TOTAL_NEW 242312 SAVED 1248064 FALLBACKS 0`, elapsed ~22386s / 6.22h) — 0 fallback.
  - Merge với v31 best (`234,497`): **`234,246`** (giảm `251`, **0.11%**; `63/1000` puzzle cải thiện) → **best mới**.
  - File: `submissions/submission_v32_merged.csv`
  - Submission Kaggle: `SubmissionStatus.COMPLETE`, public score **234,246** (`v32: v31+60k universe cap, pure 242312 fallback0 6.22h, merged with v31-best(234497) => 234246 (-251, +63 puzzles)`).
  - GitHub: push kèm cập nhật summary.
- **Nhận xét:** cap 60k cải thiện merge dù pure không tốt bằng v33/v34; chạy hết 1000 puzzle an toàn.

### v33 - v32 + incremental bitmask local search (đã nộp)
- **Ý tưởng:** tăng tốc local search bằng đánh giá union DAG incremental (bitmask/cache), để dùng budget thời gian hiệu quả hơn.
- **Cách làm:** `src/v33_solve.py`, `kaggle_kernels/v33/`; LS bitmask incremental (không đổi DP); budget `TOTAL_BUDGET=26000s`, `EMERGENCY_SKIP=31000s`, `MAX_SHARE=32s`.
- **Kết quả:**
  - Kaggle kernel pure fresh: **`240,304`** (`TOTAL_OLD 1490376 TOTAL_NEW 240304 SAVED 1250072 FALLBACKS 0`, elapsed ~18330s / 5.09h) — 0 fallback.
  - Merge với v34 best (`235,697`): **`234,658`** (giảm `1,039`, **0.44%**; `196/1000` puzzle cải thiện) → **best mới**.
  - File: `submissions/submission_v33_merged.csv`
  - Submission Kaggle: `SubmissionStatus.COMPLETE`, public score **234,658** (`v33: v32+incremental bitmask LS, pure 240304 fallback0 5.09h, merged with v34-best(235697) => 234658 (-1039, +196 puzzles)`).
  - GitHub: push kèm cập nhật summary.
- **Nhận xét:** pure v33 hơi kém v34 (240,304 vs 239,620) nhưng vẫn clean/không timeout; merge với v34 mang thêm gain (234,658).

### v34 - v33 + faster DP loops + alt64 (đã nộp)
- **Ý tưởng:** giảm overhead DP (active bases / pow2 index), giữ LS incremental, tăng alt lên 64.
- **Cách làm:** `src/v34_solve.py`, `kaggle_kernels/v34/`; DP loop nhanh hơn; alt 64; budget `TOTAL_BUDGET=26000s`, `EMERGENCY_SKIP=31000s`, `MAX_SHARE=32s`.
- **Kết quả:**
  - Kaggle kernel pure fresh: **`239,620`** (`TOTAL_OLD 1490376 TOTAL_NEW 239620 SAVED 1250756 FALLBACKS 0`, elapsed ~17000s / 4.72h) — không timeout, 0 fallback.
  - Merge với v30 best (`238,547`): **`235,697`** (giảm `2,850`, **1.19%**; `365/1000` puzzle cải thiện) → **best mới**.
  - File: `submissions/submission_v34_merged.csv`
  - Submission Kaggle: `SubmissionStatus.COMPLETE`, public score **235,697** (`v34: v33+fast DP loops+alt64 LS, pure 239620 fallback0 4.72h, merged with v30-best(238547) => 235697 (-2850, +365 puzzles)`).
  - GitHub: push kèm code/kernel/summary.
- **Nhận xét:** khắc phục timeout là đòn bẩy lớn nhất (pure 239,620 với 0 fallback, tốt hơn cả pure v23 245,422). Gain thực đến từ chạy hết 1000 puzzle trong budget + cap 60k + LS incremental.

### v35 - v34 + DAG recombination alt augmentation (đã nộp)
- **Ý tưởng:** sau DP, bổ sung alternative tái tổ hợp từ các giá trị đã có trong DAG union (add/sub/mul/quotrem) để LS có đường thoát local optimum tốt hơn.
- **Cách làm:** `src/v35_solve.py`, `kaggle_kernels/v35/`; thêm `_augment_alt_from_dag()` trước local search; tăng max restarts/no-improve (`40/12`); budget `26000/31000`.
- **Kết quả:**
  - Kaggle kernel pure fresh: **`239,274`** (`TOTAL_OLD 1490376 TOTAL_NEW 239274 SAVED 1251102 FALLBACKS 0`, elapsed ~24257s / 6.74h) — 0 fallback.
  - Merge với v32 best (`234,246`): **`233,393`** (giảm `853`, **0.36%**; `249/1000` puzzle cải thiện) → **best mới**.
  - File: `submissions/submission_v35_merged.csv`
  - Submission Kaggle: `SubmissionStatus.COMPLETE`, public score **233,393** (`v35: v34+DAG augmentation+restarts, pure 239274 fallback0 6.74h, merged with v32-best(234246) => 233393 (-853, +249 puzzles)`).
  - GitHub: push kèm cập nhật summary.
- **Nhận xét:** DAG augmentation + restarts rộng hơn cho gain rõ hơn v34/v33 khi merge; pure vẫn sạch 0 fallback.

### v36 - v34 + divisor-product candidates + DAG augmentation (đã nộp)
- **Ý tưởng:** bổ sung ứng viên nhân từ tích các cặp divisor của target (khi tích nằm trong universe/divisor-set) và thêm DAG recombination augmentation (rẻ) để LS có thêm lựa chọn; giữ budget an toàn.
- **Cách làm:** `src/v36_solve.py`, `kaggle_kernels/v36/`; base v34 + divisor-product mul candidates + `_augment_alt_from_dag()` (1.0s cap) + restarts 20/no-improve 8; budget `26000/31000`, `MAX_SHARE=32`.
- **Kết quả:**
  - Kaggle kernel pure fresh: **`238,903`** (`TOTAL_OLD 1490376 TOTAL_NEW 238903 SAVED 1251473 FALLBACKS 0`, elapsed ~24260s / 6.74h) — 0 fallback.
  - Merge với v35 best (`233,393`): **`232,598`** (giảm `795`, **0.34%**; `211/1000` puzzle cải thiện) → **best mới**.
  - File: `submissions/submission_v36_merged.csv`
  - Submission Kaggle: `SubmissionStatus.COMPLETE`, public score **232,598** (`v36: v34+divisor-product+DAG aug, pure 238903 fallback0 6.74h, merged with v35-best(233393) => 232598 (-795, +211 puzzles)`).
  - GitHub: push kèm cập nhật summary.
- **Nhận xét:** divisor-product candidates + DAG augmentation cho gain merge ổn, pure sạch 0 fallback.

### v37 - v34 + expanded quotrem bases + divisor-product + DAG augmentation (đã nộp)
- **Ý tưởng:** mở rộng tập base cho quotrem (thêm divisor/factor phát hiện từ target/shifted/quotient pairs, có chặn kích thước) để DP có thêm cách phân tích `q*B+r`; kết hợp divisor-product candidates + DAG augmentation.
- **Cách làm:** `src/v37_solve.py`, `kaggle_kernels/v37/`; base v34 + expanded `bases_global` (capped) + divisor-product mul candidates + `_augment_alt_from_dag()` (1.0s cap) + restarts 20/no-improve 8; budget `26000/31000`, `MAX_SHARE=32`.
- **Kết quả:**
  - Kaggle kernel pure fresh: **`1,345,559`** (`FALLBACKS 796`, elapsed ~31070s / 8.63h) — quá chậm, bị emergency skip phần lớn.
  - Merge với v36 best (`232,598`): **`232,569`** (giảm `29`; `+15/1000`) → best mới.
  - File: `submissions/submission_v37_merged.csv`
  - Submission Kaggle: `SubmissionStatus.COMPLETE`, public score **232,569**.
  - GitHub: push kèm cập nhật summary.
- **Nhận xét:** mở rộng base/candidate làm nặng solver, fallback nhiều; chỉ salvage được ít puzzle.

### v38 - v37 + decimal-anchor subtraction candidates (đã nộp, không cải thiện merge)
- **Ý tưởng:** bổ sung phân tích kiểu trừ từ anchor thập phân (`10^k`, `2*10^k`, `5*10^k`) cho `v = B-rem`.
- **Cách làm:** `src/v38_solve.py`, `kaggle_kernels/v38/`; base v37 + `dec_pow_list` subtraction candidates trong DP; budget `26000/31000`, `MAX_SHARE=32`.
- **Kết quả:**
  - Kaggle kernel pure fresh: **`1,343,459`** (`FALLBACKS 795`, ~31022s / 8.62h).
  - Merge với v37 best (`232,569`): **`232,569`** (không cải thiện, `+0/1000`).
  - File: `submissions/submission_v38_merged.csv`
  - Submission Kaggle: `SubmissionStatus.COMPLETE`, public score **232,569**.
  - GitHub: push kèm cập nhật summary.
- **Nhận xét:** không có gain; vẫn bị timeout/fallback nặng.

### v39 - v38 + target-as-base quotrem decomposition (đã nộp)
- **Ý tưởng:** dùng chính các target làm base quotrem (`t = q*b + r`, b cũng là target) để chia sẻ cấu trúc giữa các target lớn.
- **Cách làm:** `src/v39_solve.py`, `kaggle_kernels/v39/`; base v38 + target-to-target quotrem decomposition + thêm target vào `bases_global` (capped); budget `26000/31000`, `MAX_SHARE=32`.
- **Kết quả:**
  - Kaggle kernel pure fresh: **`1,352,239`** (`FALLBACKS 802`, ~31036s / 8.62h).
  - Merge với v38 best (`232,569`): **`232,568`** (giảm `1`; `+1/1000`).
  - File: `submissions/submission_v39_merged.csv`
  - Submission Kaggle: `SubmissionStatus.COMPLETE`, public score **232,568**.
  - GitHub: push kèm cập nhật summary.
- **Nhận xét:** gain rất nhỏ; overhead vẫn quá lớn.

### v40 - v39 + wider direct a*b+c candidates (đã nộp)
- **Ý tưởng:** mở rộng ứng viên trực tiếp `v = a*b +/- c` cho target/giá trị phù hợp.
- **Cách làm:** `src/v40_solve.py`, `kaggle_kernels/v40/`; base v39 + direct candidates rộng hơn (có chặn theo target/kích thước); budget `26000/31000`, `MAX_SHARE=32`.
- **Kết quả:**
  - Kaggle kernel pure fresh: **`1,396,792`** (`FALLBACKS 844`, ~31063s / 8.63h).
  - Merge với v39 best (`232,568`): **`232,558`** (giảm `10`; `+9/1000`).
  - File: `submissions/submission_v40_merged.csv`
  - Submission Kaggle: `SubmissionStatus.COMPLETE`, public score **232,558**.
  - GitHub: push kèm cập nhật summary.
- **Nhận xét:** direct-candidate rộng làm solver chậm hơn nữa; chỉ salvage được vài puzzle.

### v41 - v40 + smooth quotrem bases (đã nộp)
- **Ý tưởng:** thêm bases 3/5-smooth (`2^a*3^b*5^c`) cho quotrem.
- **Cách làm:** `src/v41_solve.py`, `kaggle_kernels/v41/`; base v40 + smooth-number bases (capped by limit); budget `26000/31000`, `MAX_SHARE=32`.
- **Kết quả:**
  - Kaggle kernel pure fresh: **`1,441,763`** (`FALLBACKS 888`, ~31059s / 8.63h).
  - Merge với v40 best (`232,558`): **`232,554`** (giảm `4`; `+3/1000`) → **best mới**.
  - File: `submissions/submission_v41_merged.csv`
  - Submission Kaggle: `SubmissionStatus.COMPLETE`, public score **232,554**.
  - GitHub: push kèm cập nhật summary.
- **Nhận xét:** hướng thêm candidate/base trong v37-v41 làm tăng mạnh thời gian/puzzle và gây fallback hàng loạt; gain merge rất nhỏ. Cần quay lại hướng nhẹ/nhanh hoặc đổi kiến trúc solver để tiến sát top 1.

### v42 - v36 base + decimal-anchor subtraction (đã nộp)
- **Ý tưởng:** quay lại base nhanh v36 (0 fallback) và chỉ thêm decimal-anchor subtraction (`10^k/2*10^k/5*10^k`) — thay đổi rất nhẹ.
- **Runtime check:** v36 local mẫu 21 puzzle mean 31.43s (proj local 8.73h) ~ Kaggle thực tế 6.74h (hệ số ~0.77). v42 local (đo có contention) mean 41.68s; thay đổi thực tế gần như không tăng cost so với v36 => dự kiến Kaggle ~6.8-7.5h, an toàn <9.5h.
- **Cách làm:** `src/v42_solve.py`, `kaggle_kernels/v42/`; base v36 + `dec_pow_list` subtraction; budget `26000/31000`, `MAX_SHARE=32`.
- **Kết quả:**
  - Kaggle kernel pure fresh: **`238,734`** (`FALLBACKS 0`, ~23895s / 6.64h) — 0 fallback.
  - Merge với v43 best (`231,913`): **`231,889`** (giảm `24`; `+11/1000`) → **best mới**.
  - File: `submissions/submission_v42_merged.csv`
  - Submission Kaggle: `SubmissionStatus.COMPLETE`, public score **231,889**.
  - GitHub: push kèm cập nhật summary.
- **Nhận xét:** thay đổi nhẹ, an toàn; cho gain merge nhỏ.

### v43 - v42 + small prime-power bases (đã nộp)
- **Ý tưởng:** bổ sung bases lũy thừa prime nhỏ (3/5/7/9/11/13 powers) để quotrem có thêm radix; chi phí nhỏ.
- **Runtime check:** sanity sequential cho thấy overhead có thể cao hơn dự đoán contention, nhưng kernel có budget guard. Thực tế Kaggle an toàn.
- **Cách làm:** `src/v43_solve.py`, `kaggle_kernels/v43/`; budget `26000/31000`, `MAX_SHARE=32`.
- **Kết quả:**
  - Kaggle kernel pure fresh: **`238,607`** (`FALLBACKS 0`, ~23653s / 6.57h) — an toàn, 0 fallback.
  - Merge với v41 best (`232,554`): **`231,913`** (giảm `641`, **0.28%**; `+170/1000`) → **best mới**.
  - File: `submissions/submission_v43_merged.csv`
  - Submission Kaggle: `SubmissionStatus.COMPLETE`, public score **231,913**.
  - GitHub: push kèm cập nhật summary.
- **Nhận xét:** prime-power bases nhỏ giúp thêm lựa chọn quotrem; chạy nhanh và cho gain merge rõ rệt.

### v44 - v42 + slightly more LS restarts (đã nộp)
- **Ý tưởng:** tăng nhẹ restarts/no-improve (24/10) nhưng vẫn bị deadline-bound bởi budget/share.
- **Runtime check:** LS đã có deadline-bound; tăng trần restart không làm vượt budget tổng (kernel cắt theo wall-clock). Dự kiến ~7-8h Kaggle, an toàn.
- **Cách làm:** `src/v44_solve.py`, `kaggle_kernels/v44/`; budget `26000/31000`, `MAX_SHARE=32`.
- **Kết quả:**
  - Kaggle kernel pure fresh: **`238,746`** (`FALLBACKS 0`, ~24355s / 6.77h) — 0 fallback.
  - Merge với v42 best (`231,889`): **`231,888`** (giảm `1`; `+1/1000`) → **best mới**.
  - File: `submissions/submission_v44_merged.csv`
  - Submission Kaggle: `SubmissionStatus.COMPLETE`, public score **231,888**.
  - GitHub: push kèm cập nhật summary.
- **Nhận xét:** gain rất nhỏ.

### v45 - v36 + target-as-base quotrem decomposition (đã nộp)
- **Ý tưởng:** quay lại base v36 và chỉ thêm target-as-base quotrem (`t=q*b+r`, b là target) + target vào `bases_global` (thay đổi nhỏ, ít base).
- **Runtime check (sequential sanity):** v36 mean 27.13s vs v45 mean 29.36s (~1.08x) trên mẫu 3 puzzle (`0005/0519/0037`) => dự kiến ~7.3h Kaggle, an toàn.
- **Cách làm:** `src/v45_solve.py`, `kaggle_kernels/v45/`; budget `26000/31000`, `MAX_SHARE=32`.
- **Kết quả:**
  - Kaggle kernel pure fresh: **`239,351`** (`FALLBACKS 0`, ~24071s / 6.69h).
  - Merge với v44 best (`231,888`): **`231,478`** (giảm `410`; `+123/1000`) → **best mới**.
  - File: `submissions/submission_v45_merged.csv`
  - Submission Kaggle: `SubmissionStatus.COMPLETE`, public score **231,478**.
  - GitHub: push kèm cập nhật summary.
- **Nhận xét:** pure không đặc biệt tốt nhưng merge cho gain rõ rệt (+123 puzzles) nhờ decomposition theo target-as-base bổ sung đường mới.

### v46 - v45 + decimal-anchor subtraction (đã nộp)
- **Ý tưởng:** kết hợp v45 (target-as-base) + decimal-anchor subtraction (v42) — cả hai đều thay đổi nhỏ.
- **Runtime check (sequential sanity):** v36 mean 21.65s vs v46 mean 22.53s (~1.04x) trên mẫu 3 puzzle => dự kiến ~7.0h Kaggle, an toàn.
- **Cách làm:** `src/v46_solve.py`, `kaggle_kernels/v46/`; budget `26000/31000`, `MAX_SHARE=32`.
- **Kết quả:**
  - Kaggle kernel pure fresh: **`239,086`** (`FALLBACKS 0`, ~22969s / 6.38h).
  - Merge với v47 best (`231,084`): **`231,047`** (giảm `37`; `+15/1000`) → **best mới**.
  - File: `submissions/submission_v46_merged.csv`
  - Submission Kaggle: `SubmissionStatus.COMPLETE`, public score **231,047**.
  - GitHub: push kèm cập nhật summary.
- **Nhận xét:** kết hợp target-as-base + decimal anchors cho gain merge thêm.

### v47 - v46 + small prime-power bases (đã nộp)
- **Ý tưởng:** bổ sung một ít prime-power bases (3^k,5^k,7^k, rất nhỏ) trên nền v46 để tăng lựa chọn quotrem.
- **Runtime check (sequential sanity):** v36 mean 27.04s vs v47 mean 28.23s (~1.04x) trên mẫu 3 puzzle => dự kiến ~7.0h Kaggle, an toàn.
- **Cách làm:** `src/v47_solve.py`, `kaggle_kernels/v47/`; budget `26000/31000`, `MAX_SHARE=32`.
- **Kết quả:**
  - Kaggle kernel pure fresh: **`239,225`** (`FALLBACKS 0`, ~24124s / 6.70h).
  - Merge với v45 best (`231,478`): **`231,084`** (giảm `394`; `+101/1000`) → **best mới**.
  - File: `submissions/submission_v47_merged.csv`
  - Submission Kaggle: `SubmissionStatus.COMPLETE`, public score **231,084**.
  - GitHub: push kèm cập nhật summary.
- **Nhận xét:** kết hợp target-as-base + decimal anchors + prime-power bases cho gain merge tốt.

### v48 - v47 + 11/13 prime-power bases (đã push, chờ kết quả Kaggle)
- **Ý tưởng:** bổ sung thêm 11^k,13^k prime-power bases (rất ít) trên nền v47.
- **Runtime check (sequential sanity):** v36 mean 21.09s vs v48 mean 22.65s (~1.07x) trên mẫu 3 puzzle => dự kiến ~7.2h Kaggle, an toàn.
- **Cách làm:** `src/v48_solve.py`, `kaggle_kernels/v48/`; budget `26000/31000`, `MAX_SHARE=32`.
- **Trạng thái:** đã push Kaggle (`lhngphngchi/santa-2026-v48-solver`), đang chạy.

### v49 - v48 + 17/19 prime-power bases (đã push, chờ kết quả Kaggle)
- **Ý tưởng:** bổ sung thêm 17^k,19^k prime-power bases (rất ít) trên nền v48.
- **Runtime check (sequential sanity):** v36 mean 20.91s vs v49 mean 23.10s (~1.10x) trên mẫu 3 puzzle => dự kiến ~7.4h Kaggle, an toàn.
- **Cách làm:** `src/v49_solve.py`, `kaggle_kernels/v49/`; budget `26000/31000`, `MAX_SHARE=32`.
- **Trạng thái:** đã push Kaggle (`lhngphngchi/santa-2026-v49-solver`), đang chạy.

### v50 - v49 + 23/29/31 prime-power bases + stronger LS (đã push, chờ kết quả Kaggle)
- **Ý tưởng:** gộp thêm prime-power bases 23/29/31 và tăng nhẹ LS (max_sweeps/no_improve, deadline-bounded) để tăng gain nhanh hơn nhưng vẫn an toàn.
- **Runtime check:** sanity tuần tự cho thấy overhead nhỏ/nhiễu; thay đổi chủ yếu là thêm bases tĩnh + LS có deadline-bound. Budget guard `26000/31000`, `MAX_SHARE=32` giữ an toàn.
- **Cách làm:** `src/v50_solve.py`, `kaggle_kernels/v50/`.
- **Trạng thái:** đã push Kaggle (`lhngphngchi/santa-2026-v50-solver`), đang chạy.

### v51 - v50 + 53/59 prime-power bases + extra decimal anchors (đã push, chờ kết quả Kaggle)
- **Ý tưởng:** thêm 53/59 prime-power bases và mở rộng decimal anchors (1,2,4,5,8 * 10^k) để tăng lựa chọn decomposition/quotrem.
- **Runtime check (sequential sanity):** v36 mean 20.83s vs v51 mean 27.44s (~1.32x mẫu nhỏ, nhiễu) — thay đổi vẫn là bases/anchors tĩnh; kernel có budget guard nên an toàn.
- **Cách làm:** `src/v51_solve.py`, `kaggle_kernels/v51/`; budget `26000/31000`, `MAX_SHARE=32`.
- **Trạng thái:** đã push Kaggle (`lhngphngchi/santa-2026-v51-solver`), đang chạy.

### v52 - v50 + 37/41/43/47 prime-power bases (đã push, chờ kết quả Kaggle)
- **Ý tưởng:** bổ sung thêm prime-power bases 37/41/43/47 (rất nhỏ) để tăng lựa chọn quotrem.
- **Runtime check (sequential sanity):** v36 mean 23.47s vs v52 mean 26.97s (~1.15x mẫu nhỏ, nhiễu) — thay đổi chỉ thêm vài bases tĩnh; kỳ vọng an toàn với budget guard.
- **Cách làm:** `src/v52_solve.py`, `kaggle_kernels/v52/`; budget `26000/31000`, `MAX_SHARE=32`.
- **Trạng thái:** đã push Kaggle (`lhngphngchi/santa-2026-v52-solver`), đang chạy.
