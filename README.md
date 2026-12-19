# DeskMate Projection · PCB 实物投影助手

把 PCB 工程变成投在实物上的视觉说明书。选一组料，找到袋子，看着板上的光逐颗放好。想知道一根线去了哪里，就选中网络，让走向和端点亮起来。

适合手工贴装和查线。桌面程序离线运行，电脑负责操作，扩展屏上的投影仪负责指位置。现阶段用人眼检查对齐和装配结果，软件没有连接摄像头或控制焊接工具。

![用配套纸板演示 R12 和同组待贴位置](docs/placement.png)

## 先在纸上试一遍

1. 在 Windows 上安装 Python 3.12，下载并解压整个项目，双击 **start.cmd**。首次运行会在项目内创建虚拟环境并从 Python 包索引安装依赖。如果已有本地打包版本，直接启动 DeskMatePCB.exe 并保留旁边的 _internal 文件夹。
2. 从首页打开[校准纸](output/pdf/FirstLight.pdf)，A4 按 100% 打印，量一下 50 mm 标尺。点「试用纸上校准板」。没有投影仪时只看预览也能操作。
3. 用 HDMI 接入投影仪。按 Win + P 选「扩展」，在软件右上角选择投影屏幕，点「打开投影」。如果选到了电脑主屏，按 Esc 退出。
4. 固定纸和投影仪，尽量正对。把预览中的四个十字拖到与实物板框重合。依次核对左上、右上、右下、左下、中心和几个相距较远的焊盘。对不齐就先调整高度、焦距或位置。确认后才能投出贴装标记。
5. 在右边点 22Ω。把料盘切到 2，点第 1 行第 3 列，模拟登记一袋电阻。当前件 R12 有黄色指针，其他五颗是青框。按空格确认一颗，指针就移到下一颗。已完成的框会消失。点击同一格可以解除关联。
6. 选择「查线路」。SIGNAL 沿纸上的灰线走，GND 在练习工程中只有焊盘。软件不会把同名焊盘直接连成一条虚构的线。

[练习工程](examples/FirstLight.kicad_pcb) 是 100 × 60 mm 的纸面测试图，仅用于验证显示。控制窗截图来自该工程。实际投影精度有待在你的设备上测量。

![四角校准和焊盘复核](docs/alignment.png)
![同名网络里的实际走线](docs/route.png)

## 用自己的工程

| 输入 | 当前范围 |
| --- | --- |
| 嘉立创 EDA 专业版 .epcb2 | 明文板图、随附封装和元件属性、走线、过孔及焊盘网络 |
| .eprj3 或工程目录 | 保留完整的 pcb 子目录，存在多块板时可选择 |
| .epro2 | 实验性读取包含单个可读 .epru 的压缩工程，可选其中一块 PCB |
| KiCad .kicad_pcb | 使用 kiutils，支持直线及矩形 Edge.Cuts、常见封装、直线走线及过孔 |

拖入原始工程，先核对尺寸、板面、方向和「解析详情」。板上有缺口或圆角时按板框外接矩形定位。当前版本以焊盘包围框近似器件占位，缺少焊盘时仅标元件原点。异形焊盘会简化，覆铜区域和部分弧线未显示。单张图片、Gerber、网表和物料表各自都不能提供本程序需要的完整装配信息。

- **取料**　按位号、数值、封装、料号等检索。类别用位号前缀提示。规格相近也可能是不同物料，请核对供应商编号、精度和额定值。可以载入裁到网格边缘的料盘照片，先设置行列数，再逐组点击关联。换料袋后更新料位。
- **贴装**　按同面、类别、料号、型号、数值和封装分组。顺序是找料辅助，不代表厂商规定的工艺顺序。粉圈只表示文件中编号为 1 的焊盘，不能据此判断所有器件的正负极。核对丝印、BOM、装配图和器件规格书，遇到不一致就暂停。
- **查线**　青色实线是当前面，紫色虚线是其他层，黄圈标过孔。提示来自设计数据，不证明实板已经导通。
- **换板**　每一块实物选不同的板号。换面、换屏幕或重新打开投影都要确认对齐。板、支架、镜头或投影设置有移动时请重新校准。软件不会自动发现位移，也不能消除非线性镜头畸变。
- **本地数据**　料盘照片只保存原路径。按工程内容和板名区分进度与校准，保存在系统应用数据目录的 DeskMatePCB 下。工程内容或文件名改变会启用新记录。导出 JSON 包含元件、料位、焊盘、板框和网络，单位毫米，原点在顶面板框左上，向右、向下为正。料位是盘号及从零开始的行列号。请把导出的设计数据当作自己的工程文件保管。

| 按键 | 操作 |
| --- | --- |
| 1 至 4，方向键，Shift | 校准时选角，按投影像素微调，按住 Shift 每次移动 10 像素 |
| Enter | 确认校准，或在搜索框中跳转 |
| 左右方向键 | 切换元件或网络，不改变完成记录 |
| 空格 | 确认当前件并找下一颗，可以按「撤销」退回 |
| B，Esc | 暂时黑屏或恢复，关闭投影 |

## 开发与验证

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe app.py
```

在 Windows 上构建本地目录版并做离屏自检。

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.22.3
.\.venv\Scripts\python.exe -m PyInstaller --onedir --windowed --name DeskMatePCB --add-data "examples/FirstLight.kicad_pcb:examples" --add-data "output/pdf/FirstLight.pdf:output/pdf" app.py
.\dist\DeskMatePCB\DeskMatePCB.exe --self-test
```

重新生成 PDF 可另装 reportlab 和 fonttools，执行 `python -m examples.print_sheet 路径/NotoSansSC-VF.ttf`。日常使用无需安装这两个包。

## 为什么从板图开始

我们希望把说明书带到双手工作的地方。机器先把能从文件核实的尺寸、关系和位置准确显示出来，遇到缺失数据时说明边界，给人留下检查和纠错的机会。以后加入相机、自动校准或其他制造工具时，设计位置、传感器测量值和人工确认应该分别记录。

工程解析集中在 loader.py 和 easyeda.py。board.py 保存毫米坐标及原始关系。projection.py 负责平面变换与输出，rack.py 管理找料，app.py 管理操作和进度。添加新的板图格式时优先实现转换到 Board 的适配器，并用真实尺寸和端点测试。

交互参考了[投影辅助 PCB 贴片](https://www.bilibili.com/video/BV1PL1SzLEmi/)。文件处理参考 [EasyEDA 工程说明](https://github.com/easyeda/easyeda-eprj3-format) 和[公开示例](https://github.com/easyeda/easyeda-viewer)。项目未收录参考视频、第三方板图或个人工作文件。

独立应用源码采用 MIT 许可。PySide6、kiutils 和其他第三方组件沿用各自许可。
