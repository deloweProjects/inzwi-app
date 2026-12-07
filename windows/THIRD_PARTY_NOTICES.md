# Third-party notices

Inzwi includes code adapted from the projects below. Each keeps its own licence.

## SightBuddy

Inzwi's offline sight (`src/sight/offline/`: light level, colour, object names and matching,
object detection rules) is adapted from [SightBuddy](https://github.com/TommiMkl/SightBuddy)
(commit a20c5a30), rewritten from Kotlin to Python for Windows.

```
MIT License

Copyright (c) 2026 Drophouse Ltd

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Downloaded on request (not in this repository)

- **EfficientDet-Lite0**, the offline object detection model, by Google, Apache-2.0. Fetched by
  `scripts/download_sight_models.py` together with its licence file into `models/sight/`.
- **LiteRT** (`ai-edge-litert`), the runtime that runs it, by Google, Apache-2.0 (pip package).

## Built into Windows

- **Windows.Media.Ocr**, used for reading text offline, is part of Windows 10/11.
