# Step 19 — Recognize handwritten digits on the Basys 3

> **Build from source.** Run `vivado -mode batch -source build.tcl` in [this design directory](./build.tcl) and select the bitstream from the new `build_*` folder. The original demo instructions below describe a package with a prebuilt bitstream. This repository contains the sources.


The network predicts one of ten digits from an 8 × 8 grayscale image. Training ran on the computer. During board inference the same Step 18 bitstream executes the matrix multiplications for both layers.

## Run the hardware test

1. If you downloaded this folder as a ZIP, extract it first. Keep the files together.
2. If the Step 18 benchmark just passed and the board stayed powered, leave it alone. Otherwise use Vivado Hardware Manager to program xc7a35t_0 with **basys3_grid_1m.bit** and tap and release the black Up button. Keep the FTDI timer at 2 ms for comparable timings.
3. Close other serial programs. Double-click **run_digits.cmd** and wait for 360 images. The launcher opens one detected FTDI channel B port at 1,000,000 baud, 8N1. The first eight predictions should be **4 0 9 4 6 1 1 7**.
4. Look for **1,800 matrix products and 3,600 scores matched exactly** and **354/360 (98.33%)**. A hardware run writes a timestamped **digits_board_*.csv** beside the launcher. Press a key to close.
5. Open **draw_digit.cmd**. Try **Next example** and **Classify**. Then clear the pad, draw a tall digit with the mouse and press Enter. The preview shows the exact pixels sent to the model. Esc clears the pad. Close the window before running any other serial test.

The launchers use Vivado 2025.2's Windows Python or fall back to python.exe. The hardware test needs only standard Python 3.10+ modules. The drawing window also needs Tk. From PowerShell in this folder, use `.\run_digits.cmd --list` to list ports or `.\run_digits.cmd --port COM3` to choose a known port. The same port option works with the drawing launcher.

## How to read the result

The board check and the recognition score answer different questions.

- **Did the arithmetic work?** Python checks every signed 32-bit value of every reply, even the six padded columns in the last output tile. It compares all ten final scores per image with independently saved NumPy scores. A mismatch stops the test. A failed serial connection never switches to software inference.
- **Did the model recognize the handwriting?** On the held-out set, six images receive a wrong label even with exact math. Filter the CSV for correct = 0 to inspect those images by image_index. For example, a matching score vector with a wrong predicted digit means the model made a mistake.
- **How fast was it?** Each batch_ms covers eight images together. It includes packet handling, USB and the host's partial sums, bias and activation work. Verification and CSV output are outside the timer. Each batch time appears on eight rows. Count it once per batch when adding durations.

The drawing window converts strokes to a centered grayscale image by counting filled subpixels in each cell. A hand-drawn digit can look different from the training data. The held-out accuracy applies only to the provided split. A raw score ranks the digits for that image. It is not a probability.

## How the matrix engine runs a network

An image becomes a row of 64 pixel values. Eight images fill eight rows. A single drawing uses one row and seven zero input rows. Both cases issue the same 40 requests.

| Layer | Matrix shapes | How the 8 × 8 requests fit | Requests |
|---|---|---|---:|
| Hidden | (8 × 64) × (64 × 32) | 4 groups of 8 output columns, each summed over 8 input blocks | 32 |
| Output | (8 × 32) × (32 × 10) | 2 groups of 8 output columns, each summed over 4 blocks. The second group has 2 used columns. | 8 |

The board's 4 × 4 systolic array computes each 8 × 8 request in smaller tiles. The host adds the returned partial results and one bias per output. It applies ReLU and rescales the 32 hidden activations to the range 0–127. The second layer gives ten signed scores. The index of the largest score is the prediction.

For an example, image index 637 is the first test row. The score for digit 4 is 6582, the largest of its ten scores. The image label is also 4. Labels and stored reference scores are used only for grading.

## Verify and reproduce

From this directory, use **run_digits.cmd --offline** to exercise the complete packet path with a software stand-in. Its CSV starts with **digits_offline_**. Use **draw_digit.cmd --offline** to try the interface without a board. Run **python -B -m unittest -v test_digits** for the six software tests.

Training is optional. The shipped files **model.json** and **test_digits.json** are ready to use. Run **python train.py** in Python with NumPy and the scikit-learn digits data available, or pass **--data** followed by the path to digits.csv.gz. Default output goes in a separate retrained directory. The training script uses seed 19 and NumPy's default random generator. It selects 36 images per digit before training, fits the other 1,437 for 85 epochs with Adam, and calibrates the hidden scale on training samples only. This is a new image-level split of the 1,797 scikit-learn examples. It is not a writer-independent test or the original full UCI benchmark.

Each layer uses a scale of 127 divided by its largest absolute weight. Weights are rounded to signed bytes. The first bias uses 16 times the first scale because the original inputs range from 0 to 16. For this model the hidden divisor is 62, computed from the peak training activation. Python adds 31, divides by 62 with integer floor, and clamps into 0–127. The second bias uses 16 times the two weight scales divided by 62. Both the floating-point and integer models got 354 of 360 images right in software.

The included RTL, XDC, verification sources, build script and bitstream match Step 18. To rebuild in a fresh Vivado shell use **vivado -mode batch -source build.tcl** from this directory. The target is xc7a35tcpg236-1. The existing bitstream is sufficient for both demos.

## Data and attribution

E. Alpaydin and C. Kaynak (1998), [Optical Recognition of Handwritten Digits](https://doi.org/10.24432/C50P49), UCI Machine Learning Repository. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [scikit-learn digits subset](https://scikit-learn.org/stable/modules/generated/sklearn.datasets.load_digits.html) was shuffled and split. The evaluation file preserves the selected pixel values and labels and adds original row indices and calculated scores. The network was trained and quantized for this project.
