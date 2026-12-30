# How the waveform classifier works

The classifier needs one period with 64 evenly spaced samples. Scale the cycle to 0–16, using the full range when possible. Omit the endpoint because it repeats the first sample. The absolute voltage, repetition rate and display scale do not enter the model. A wrong period estimate can lead to a wrong label even for a clean waveform.

## What the FPGA learns to distinguish

A sine wave has most of its energy in the fundamental. A triangle wave has a weaker third harmonic than a typical square wave, and a sawtooth also has a strong second harmonic. The first layer uses 32 fixed integer filters. Each of the first four harmonics has eight cosine filters with phases spaced 45° apart. Each filter has zero mean, which rejects a constant offset.

For each filter the FPGA accumulates a signed dot product, adds the bias and computes `clip((z + 23) // 47, 0, 127)`. Summing eight rectified projections approximates one harmonic's magnitude with little sensitivity to starting phase. The second layer shares a learned coefficient across those eight projections. This lets the existing 64 → 32 → 10 integer network do the entire classification with its original arithmetic.

Training fits the second layer using softmax cross-entropy and 1,200 Adam updates on batches of 256 examples. A common score shift makes each of the four weight columns nonnegative without changing the ranking. The FPGA picks the largest integer score. Classes 0–3 represent sine, square, triangle and sawtooth. The other six outputs have zero weights and a constant score of −32,768. Every valid class has a higher minimum score. Raw scores are uncalibrated and should never be displayed as probabilities.

## Synthetic evaluation

The training set contains 12,000 generated cycles with random phase, square-wave duty of 35–65%, both ramp directions, mild smoothing, varying gain and Gaussian noise. The standard deviation is drawn separately for each cycle between zero and the noise bound, relative to a nominal peak amplitude of one. Quantization maps each sample to an integer in 0–16.

The three evaluation sets each contain 1,000 examples per class. They exclude exact duplicates of training vectors, earlier evaluation vectors and each other **after** quantization. These tests use idealized cycles and omit acquisition, triggering and period estimation. They do not establish accuracy on real instruments.

| Maximum noise standard deviation | Sine | Square | Triangle | Sawtooth | Total correct |
|---|---:|---:|---:|---:|---:|
| 3.5% | 1,000 | 1,000 | 1,000 | 1,000 | 4,000 / 4,000 |
| 9% | 998 | 999 | 1,000 | 1,000 | 3,997 / 4,000 |
| 23% | 868 | 962 | 982 | 1,000 | 3,812 / 4,000 |

At the highest noise level, 132 sine waves were labeled as triangles. Very narrow pulses, mixed tones, clipping, aliasing and incorrect cycle boundaries can also confuse the network. The classifier always chooses one of the four shapes. Reject flat or nonperiodic inputs before interpreting its answer.

## Reproduce the results

Run `python model.py` from this folder to compare all ROM words and biases with the integer reference. Both inference and ROM verification use the Python standard library. Optional retraining with `python train.py --out retrained` requires NumPy. The included model was produced using NumPy 2.3.0 on Windows. The trainer generates the data locally. It writes model.json, weights.mem and biases.mem into the chosen folder.

The shipped files reproduced byte-for-byte on a second training run. The Python integer scorer also matched the vectorized evaluation on all 120,000 outputs from the three synthetic sets. A changed set of weights requires rebuilding the FPGA bitstream and using the corresponding model.json for host checks.
