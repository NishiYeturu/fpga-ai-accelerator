# Ten digits in your own handwriting

> **Build from source.** Run `vivado -mode batch -source build.tcl` in [this design directory](../Digits/build.tcl) and select the bitstream from the new `build_*` folder. The original demo instructions below describe a package with a prebuilt bitstream. This repository contains the sources.


Use this as a quick check of how the current classifier handles your everyday writing. The model, pixel conversion and Basys 3 design are unchanged. This test does not train the model.

1. If you have the ZIP, extract it. Leave the Step 18 bitstream loaded. If the board lost power, use Vivado Hardware Manager to program it with the included basys3_grid_1m.bit, then tap and release Up.
2. Close the previous drawing window so it releases COM3. Double-click **start.cmd** on Windows. The launcher uses the Python bundled with Vivado 2025.2 or a Python installation with Tk on the Windows path.
3. Draw the digit named at the top, at your usual pace. Press **Enter** or click **Next**. Use Esc to clear an accidental mark. For a first-attempt score, keep each first intentional drawing, even when it looks a little messy.
4. After the tenth digit, click **Show results** or press Enter. If a serial error appears, keep the window open, fix the connection and choose **Retry**. All ten drawings stay in memory.
5. Look at the missed digits. The tiles show what each drawing looked like after conversion to an 8 × 8 grid. **Target** is the requested digit and **Read** is the model prediction. **New round** reshuffles the prompts.

**Save locally** is optional. It writes one timestamped JSON file next to the launcher containing the ten 8 × 8 grids, targets, predictions and integer class scores. It does not include the original mouse paths. Closing the window or starting a new round discards unsaved results.

## How to interpret a round

The ten prompts appear in random order and the predictions stay hidden until the end. The program sends only pixel data and model weights for inference. Each prediction is independent. Repeated predictions are allowed. A ten-drawing check changes by ten percentage points with each mistake, so record the count and which digits were confused. The model's score on the separate 360-image dataset answers a different question.

The original 64 → 32 → 10 network processes the first eight drawings together and the last two in a second batch with six zero input rows. The board computes 40 matrix products per batch at 1,000,000 baud. Python verifies every reply, combines partial sums, applies biases and ReLU, and picks the highest score. The USB port opens only for scoring and closes again afterward.

## Optional commands

In PowerShell from the extracted directory, use `.\start.cmd --list` for port detection, `.\start.cmd --port COM3` to specify a known port, or `.\start.cmd --offline` to try the UI without a board. Hardware mode never switches to simulation on error. Run `python -B -m unittest -v test_round` for the offline numerical and error-handling checks.

## Attribution

The original network and the examples used by the offline tests derive from E. Alpaydin and C. Kaynak (1998), [Optical Recognition of Handwritten Digits](https://doi.org/10.24432/C50P49), UCI Machine Learning Repository, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The project split the 1,797 images in scikit-learn's digits subset, trained and quantized the network on 1,437 and added reference scores for the remaining 360. The ten live drawings come only from the current session.
