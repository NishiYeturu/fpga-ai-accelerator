# Step 24 • An onboard digit classifier

> **Build from source.** Run `vivado -mode batch -source build.tcl` in [this design directory](./build.tcl) and select the bitstream from the new `build_*` folder. The original demo instructions below describe a package with a prebuilt bitstream. This repository contains the sources.


The Basys 3 stores the augmented network and computes both layers, activation and the winning class. The computer converts strokes into 64 grayscale pixel values and displays the result. No weights, partial sums or target labels travel to the board during inference.

## First run

1. Close windows that have COM3 open. Keep the FTDI latency timer at 2 ms if you want to compare wall times with earlier runs. If you downloaded this package, extract it first.
2. Open Vivado Hardware Manager, choose **Open Target → Auto Connect**, right-click **xc7a35t_0** and choose **Program Device**. Use **basys3_digits.bit**. Leave the probes file blank and click **Program**. Once programming finishes, tap and release the black Up button.
3. Double-click **test.cmd**. Check for 360 matching predictions, 3,600 exact raw scores, 354 correctly labeled images and a PASS for all four request formats. The script saves the actual outputs in a new CSV. The model itself misclassifies six digits. Any difference from the reference scores needs investigation.
4. Open **draw.cmd**. Draw a digit and press Enter. The LED numbered 0 through 9 shows the first image's predicted class. LD15 indicates that a valid result exists. Holding Down shows elapsed core clocks as a 16-bit binary value. Press Up to reset. Close the pad to release the serial port before another test.
5. Use **replay.cmd** to test the latest original handwriting_*.json in the sibling Handwriting directory. To choose a particular saved round, run the launcher with the file path as its argument. Personal rounds are not bundled.

Programming by JTAG is temporary. After a power cycle, reload this bitstream. To use the previous Compare, Handwriting or Digits programs, reload **basys3_grid_1m.bit** from the earlier project. Each uses a different serial protocol.

## What moved onto the FPGA

The previous drawing demo took 40 matrix requests and combined the products in Python. This design sends a single request for a drawing. It can also handle four images in one request. Each row of the existing 4 × 4 array handles one image. In single-image mode, three rows get zeros.

* The 608 × 32-bit weight ROM contains 2,368 signed 8-bit weights plus 64 zero bytes for padding. The first 512 words hold the input-to-hidden weights and the last 96 hold the hidden-to-output weights. Each word feeds four columns. The separate bias ROM contains 42 signed biases and two zeros.
* The first eight tiles compute 32 hidden outputs per image. The bias is added once. Negative values go to zero. The remaining values are divided by 47, rounded to the nearest integer and capped at 127. The fixed multiplier and shift give the same quotient for every input in the clamped range.
* Three more tiles compute ten signed scores. The final two columns are ignored. The index of the greatest signed score wins. Exact ties go to the lowest digit.
* The FPGA counter excludes UART reception, padding the input, returning the result and host work. For this schedule it should report 1,656 clocks, or 16.56 microseconds at 100 MHz, for either batch size. The default test also measures single-image compact round trips. These two times answer different questions.

## Serial interface

Use 1,000,000 baud, 8N1. Wait for each complete reply before the next request. Every frame ends with the bytewise XOR of all preceding bytes, including the header. Pixels are row-major bytes from 0 through 16. Invalid pixels, bad checksums and abandoned frames produce no reply.

| Mode | Request header | Reply header | Request bytes | Reply bytes |
|---|---|---|---:|---:|
| One digit | D1 | 71 | 66 | 5 |
| Four digits | D4 | 74 | 258 | 8 |
| One digit with scores | E1 | 61 | 66 | 45 |
| Four digits with scores | E4 | 64 | 258 | 168 |

The reply contains a header, a 16-bit little-endian clock count, one prediction byte per image, optional signed little-endian 32-bit scores and the XOR. The ten scores for one image precede the next image. Compact mode uses 71 bytes total for one image, imposing a 710 microsecond wire-time floor even before computation or USB overhead. The drawing pad requests scores for display.

## Checks and rebuilding

The Windows launchers use Vivado 2025.2's Python or a Python 3.10+ installation with Tk. Run **test.cmd --list** in this folder to list ports or use **test.cmd --port COM3** to select one. The **test.cmd --self-test** option tests the host with a simulated responder and never opens a serial device.

Run **python export_rom.py** to reproduce weights.mem and biases.mem from augmented.json. Keep these files and expected.json together. The earlier scores embedded in test_digits.json correspond to the original model. The new test uses expected.json exclusively for the augmented scores. Use **vivado -mode batch -source build.tcl** from this folder in a fresh Vivado shell. New builds go to timestamped directories. The target is xc7a35tcpg236-1.

For timing, test results and instructions for running the simulations, see [VERIFICATION.md](VERIFICATION.md).

## Data

The original examples derive from E. Alpaydin and C. Kaynak (1998), [Optical Recognition of Handwritten Digits](https://doi.org/10.24432/C50P49), UCI Machine Learning Repository, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The project split the 1,797 scikit-learn digits examples, augmented only training data, trained and quantized the network, and added reference scores to the evaluation set. Training scripts are in the previous Compare package.
