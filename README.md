# Ableton Finger Pad

把一张打印纸变成基于视觉识别的桌面控制器：摄像头识别食指指尖落点，Python 负责区域判断，再把控制信号发给 Ableton Live。

当前示例模板已经改成：

- `A4 landscape` 横向打印
- 中间 `8` 个 finger pad
- 四角 `ArUco` 校准标记，支持自动透视校准

另外提供一个可选布局：

- [config/portrait_16pad_config.json](/C:/docs_nosync/ableton-finger-pad/config/portrait_16pad_config.json)
- `A4 portrait` 纵向打印
- `16` 个 finger pad，`4 x 4` 网格

当前版本优先解决三件事：

- 纸面区域识别
- 透视校准
- Ableton 控制链路打通

## 功能范围

- 最多同时识别 `2` 只手
- `pad` 区域：任一手的食指命中 pad 中心靶点时触发一次
- `xy` 区域：任一手的食指在区域内移动时持续发送 X/Y 参数
- 输出方式：
  - AbletonOSC
  - 可选本地 MIDI 输出

## 工程结构

```text
app.py
config/example_config.json
src/ableton_finger_pad/
tools/generate_layout_svg.py
```

## 安装

建议使用 Python 3.11。

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

如果你只走 AbletonOSC，可以先不启用 MIDI 输出；如果要触发本地 MIDI note，需要系统里已有一个可用的虚拟 MIDI 输出端口，比如 loopMIDI。

如果你想把它当成可编辑包安装，再额外执行：

```bash
pip install -e .
```

## Ableton 侧准备

1. 安装 AbletonOSC Remote Script。
2. 在 Ableton Live 的 `Preferences > Link / Tempo / MIDI` 里把控制表面切到 `AbletonOSC`。
3. 确认 Live 显示正在监听 `11000` 端口。

当前示例配置默认把 OSC 发到 `127.0.0.1:11000`。

## 运行

```bash
python app.py --config config/example_config.json
```

如果你要跑 `16 pad portrait` 版本：

```bash
python app.py --config config/portrait_16pad_config.json
```

启动后：

1. 摄像头画面会打开。
2. 默认会尝试自动识别纸张四角的 `ArUco` 校准标记。
3. 如果自动校准成功，已识别到的手指坐标会被映射到纸面毫米坐标。
4. 如果自动校准没锁定，可以按 `C` 重新触发一次标记校准。
5. 兜底方案是用鼠标依次点击纸面的四个外角：
   1. 左上
   2. 右上
   3. 右下
   4. 左下
6. 最多可同时跟踪两只手，界面会显示左右手坐标。
7. 任一手的食指精确命中某个 `pad` 中心靶点时，会触发一次动作。
8. 手指停留在 `xy` 区域时，会持续推送两个参数值。

快捷键：

- `C`：根据四角标记重新自动校准
- `R`：重新校准
- `Q`：退出

## 配置说明

配置文件在 [config/example_config.json](/C:/docs_nosync/ableton-finger-pad/config/example_config.json)。

当前示例里 `tracking.max_num_hands` 默认是 `2`，`tracking.pad_target_radius_mm` 控制每个 `pad` 中心靶点半径，默认 `8.0` mm。要更严格就调小，要更容易命中就调大。

延迟相关的几个参数：

- `camera.buffer_size`：尽量把摄像头缓冲压到最小，减少“画面已经过时”带来的拖尾
- `camera.latest_frame_only`：后台持续读摄像头，只把最新帧交给识别线程
- `tracking.processing_width`：手部识别前先缩小输入宽度，通常是最直接的降延迟手段
- `tracking.draw_landmarks`：是否绘制完整手部骨架；关闭后通常更流畅

Pad 触发相关的几个参数：

- `tracking.pad_trigger_mode`：`instant`、`dwell`、`tap_like`、`two_finger`
- `tracking.pad_dwell_ms`：`dwell` / `tap_like` 模式下，需要持续满足条件多久才触发
- `tracking.pad_stability_radius_mm`：`tap_like` 模式下，指尖在这个半径内稳定停住才算“按下”
- `tracking.pad_two_finger_margin_mm`：`two_finger` 模式下，pad 判定外扩的毫米数

说明：

- `instant`：一进中心靶区就触发，最快，但最容易误触
- `dwell`：进入中心靶区后停留一小段时间才触发
- `tap_like`：进入中心靶区后，需要在小范围内稳定停住一小段时间，最接近“碰到纸面才触发”的手感
- `two_finger`：同一只手的食指和中指必须同时落进同一个 pad 才触发；这个模式默认用整块 pad 区域判定，不再依赖中心靶区和延迟

### `pad` 示例

```json
{
  "id": "snare_clip",
  "label": "Snare Clip",
  "kind": "pad",
  "x": 80.0,
  "y": 20.0,
  "width": 55.0,
  "height": 55.0,
  "action": {
    "type": "clip_slot_fire",
    "track": 0,
    "scene": 1
  }
}
```

### `xy` 示例

```json
{
  "id": "xy_fx",
  "label": "XY FX",
  "kind": "xy",
  "x": 20.0,
  "y": 100.0,
  "width": 170.0,
  "height": 150.0,
  "x_action": {
    "type": "device_parameter",
    "track": 2,
    "device": 0,
    "parameter": 1,
    "min": 0.0,
    "max": 127.0
  },
  "y_action": {
    "type": "device_parameter",
    "track": 2,
    "device": 0,
    "parameter": 2,
    "min": 0.0,
    "max": 1.0,
    "invert": true
  }
}
```

## 支持的动作类型

### 1. `clip_slot_fire`

触发 Session View 的某个 clip slot。

```json
{
  "type": "clip_slot_fire",
  "track": 0,
  "scene": 1
}
```

### 2. `clip_fire`

直接触发指定 clip。

```json
{
  "type": "clip_fire",
  "track": 0,
  "clip": 1
}
```

### 3. `device_parameter`

映射连续值到设备参数。

```json
{
  "type": "device_parameter",
  "track": 2,
  "device": 0,
  "parameter": 1,
  "min": 0.0,
  "max": 127.0
}
```

### 4. `osc_message`

发送原始 OSC 地址和参数，便于扩展。

```json
{
  "type": "osc_message",
  "address": "/live/clip_slot/fire",
  "args": [1, 0]
}
```

### 5. `midi_note`

走本地 MIDI 输出端口发一个 note on/off。

```json
{
  "type": "midi_note",
  "note": 36,
  "velocity": 110,
  "duration_ms": 120,
  "channel": 0
}
```

## 生成打印模板

```bash
python tools/generate_layout_svg.py --config config/example_config.json --output output/paper_layout.svg
```

如果你要生成 `16 pad portrait` 的打印模板：

```bash
python tools/generate_layout_svg.py --config config/portrait_16pad_config.json --output output/paper_layout_16pad_portrait.svg
```

生成后的 SVG 可以直接打印，默认就是横向 `A4 landscape`，带：

- 四角 `ArUco` 校准标记
- 中间 `8` 个 finger pad
- 适合俯拍识别的高对比边框

## 识别策略说明

当前版本是一个稳定优先的 MVP，不做复杂“敲击速度”判定，而是采用：

- `pad`：食指命中中心靶点即触发
- `xy`：食指在区域内持续更新

双手模式下，左右手会分别维护进入/离开状态，所以两只手可以独立触发 pad，不会互相占用同一个“已进入”状态。

这样在俯拍和轻微斜拍下都更容易先跑通。如果后续要更像“真正点击”，下一步建议加：

- 指尖速度阈值
- 指尖高度/深度估计
- 多帧确认
- 防误触的抬手检测

## 下一步建议

- 把四角手动校准升级成纸面标记自动识别
- 给每个区域加可视化状态回传
- 增加双手或多指手势
- 加预设切换和模式层

## 说明

这个版本默认以 AbletonOSC 为主控制链路，同时保留了本地 MIDI 输出作为补充路径，方便做即时 note 触发。
