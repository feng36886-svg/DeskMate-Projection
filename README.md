# DeskMate Projection · 实物投影助手

有图纸时，电脑展示底图和步骤，投影仪把取件框、箭头和落位框投到固定的平面上。没有图纸时，可以从摄像头或照片开始，检查眼前的物件。手动指示和本机识别都可以离线运行。

## 现场助手

打开程序，选择「打开摄像头」或「打开照片」。没有外设时点「用示例图试一试」。首页右上角的「连接设备」显示摄像头设置、可用扩展屏和本机模型的配置状态。设备列表不会自动打开相机。

![现场助手首页](docs/start.png)

**帮我找**　输入你要找的物品，按回车。点画面可以放大细节，右键可标记疑点、请求近看或让本机 AI 检查异常。Esc 清除标记。

**带我做**　写下目标，点「带我做」。每轮只显示准备项、当前一步和核对提示。可点「朗读」用 Windows 语音播报。相机模式等你确认后再拍一帧，照片模式可以补拍继续。点击撤回会丢弃待返回的识别结果，本机已开始的计算可能还要一会儿才结束。

涉及吸尘器换电池等维修任务时，当前版本使用固定的外观核对流程。本机视觉模型尝试定位外部铭牌与连接位置，目标不明确时要求补拍。软件不会查询厂商数据库或验证具体型号，不代替对应机型的维修说明。对外壳曲面、高低差明显的零件或正在移动的物品，优先在相机画面中核对。

![用示例图寻找向上键](docs/eye.png)

**本机识别** 使用本机视觉模型。设置 DESK_VISION_PORT、DESK_VISION_MODEL 和可选的 DESK_VISION_KEY 即可接入运行在 127.0.0.1 的图文 chat completions 服务。也可在应用数据目录 DeskMatePCB 下用 vision-local.json 指明 llama.cpp 的 server、weights、projector 三个绝对路径，projector 是视觉投影权重文件。只使用自己信任的本地配置和可执行文件。模型首次加载需要时间，识别期间可以撤回。可疑点是待复核的提示。

**在实物上指位置** 需要固定相机与投影仪。按 Win + P 选择扩展，在「连接设备」里选择投影屏幕。打开画面后点「投到桌面」。先在摄像头画面点平面工作区的左上、右上、右下、左下四角，再拖动投影十字与实物上的同四点对齐。确认后，区域内的标记会用红圈指示，区域外只在电脑画面显示。投影只显示光圈。标记约 12 秒后自动清除。遮挡检测基于像素变化，可能漏检或误判。移动设备或物件后请重新对齐。程序没有驱动实体激光器、云台或机械臂。

### 给 AI 助手使用的 MCP 插件

在运行环境中安装 requirements-mcp.txt。下面示范在项目目录里注册 [Codex 本地工具](https://developers.openai.com/codex/mcp/)，使用 [Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk) 的 stdio 接口。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-mcp.txt
.\.venv\Scripts\python.exe check_mcp.py
codex mcp add deskmate_eye -- (Resolve-Path .\.venv\Scripts\python.exe).Path -B (Resolve-Path .\eye_mcp.py).Path
```

在现场助手中打开画面，确认「共享给助手」后，同一系统账户下的本地进程可通过本机管道按需取图。授权最多 10 分钟，也可主动停止，关闭窗口或切换来源自动撤销。图片会进入发起调用的助手对话，可能由云端处理。插件不能自行启动相机或投影。没有授权时，接口不会提供画面。

| 工具 | 用法 |
| --- | --- |
| desk_look | 取一张当前图像和 30 秒内有效的 frame_id。静态图标记为 still |
| desk_point | 用当前帧标出可见物体或需复核的位置。x 和 y 范围为 0 到 1000，左上为原点 |
| desk_closer | 标出需要靠近看的位置，给出请求理由并返回原画面的局部裁切 |
| desk_clear | 撤回标记并作废旧帧，防止迟到的回复再次点亮 |

每次指示消耗一次 frame_id。拿不准时请补拍近照。未启用 MCP 的环境可以正常使用本机识别。删除注册可运行 `codex mcp remove deskmate_eye`。

![软件中的方向键装配示例](docs/guide.png)

## 运行

可运行 python app.py --projects 直接进入图纸工具。安装 Python 3.12，下载并解压项目，在 Windows 上双击 **start.cmd**。首次运行会在项目内创建虚拟环境并下载依赖。如果已有本地打包版本，启动 DeskMateAssist.exe，保留旁边的 _internal 文件夹。

## 先用四张纸片体验

1. 从首页进入「图纸与 PCB」，点「试用方向键装配」。程序从[示例 SVG](examples/ArrowKeys.svg) 读取四个步骤。电脑上能直接编辑和预览。
2. 想试实物投影，可以打印[方向键练习纸](output/pdf/ArrowKeys.pdf)。剪下四张纸键帽，按方向放到左侧的深色格子里。
3. 用 HDMI 接投影仪，按 Win + P 选「扩展」。选择投影屏幕，点「打开投影」。在电脑预览中拖动四角，对准练习纸的四个十字。核对中间位置后确认。
4. 青色虚框告诉你从哪里拿，黄色实框标出放哪里。核对箭头朝向，按空格确认并继续。左右键切换，B 黑屏，Esc 关闭投影。输入文字时先离开文本框再使用快捷键。

![投影窗口的画面预览，未经实物拍摄](docs/guide-output.png)

## 制作自己的说明书

- 导入 PNG、JPEG、BMP、WebP、静态 SVG 或 PDF 单页。选择能对应到实际平面的底图，例如裁好的正视图、定位模板或俯拍图。把零件和操作区域放在同一个平面上，保留能对准的四个角。
- 点击「取件框」后拖框，松开会切到「落位框」。单击可标一个小位置。只标落位也可以。在右侧写下拿什么、怎么做、怎么确认。按「添加步骤」继续。可以重新排序、修改或删除。
- 保存为 .dguide 后，别人只需这个文件和软件就能接着用。文件含整张底图和步骤，分享前检查隐私。四角校准单独保存在本机，重新投影时需要再确认。
- 普通图片和 PDF 由人标注，软件不会从照片猜零件或工艺。带步骤标记的 SVG 可以直接生成草稿。导入后先核对每一框，尤其是旋转图形、图层和组合对象。平面变换无法补偿明显高度差、移动和镜头畸变。实物投影精度需要在设备上测量。

### 给设计工具和其他程序的接口

可在静态 SVG 的矩形、圆、椭圆、路径、多边形、组或 use 对象上写入以下属性。文件中的出现顺序就是初始步骤顺序。带 Inkscape 标签的支持对象也会作为候选步骤导入。取件位置和落位位置用对象外接矩形表示。

```xml
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">
  <rect id="bin" x="10" y="20" width="30" height="30"/>
  <rect x="130" y="40" width="30" height="30" data-step="上键"
        data-from="bin" data-action="移到黄框" data-check="箭头朝上"/>
</svg>
```

.dguide 是 UTF-8 JSON。format 固定为 deskmate.guide/1，name 是标题，png 是 Base64 编码的 PNG，steps 是有序数组。每一步含 name、action、check 三个短文本，以及 source 和 target。框用 [左, 上, 右, 下] 表示，坐标范围 0 到 1，原点在完整底图左上。缺失的框用 null 表示。未设 target 时停止该步投影提示。最多 500 步，单文件上限 64 MB。见 guide_data.py 和 test_guides.py。

## PCB 贴装与查线

![用配套纸板演示 R12 和同组待贴位置](docs/placement.png)

1. 从首页进入「图纸与 PCB」，找到「PCB 贴装与查线」。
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
.\.venv\Scripts\python.exe -m PyInstaller --onedir --windowed --name DeskMateAssist --exclude-module mcp --add-data "examples/FirstLight.kicad_pcb:examples" --add-data "examples/ArrowKeys.svg:examples" --add-data "output/pdf/FirstLight.pdf:output/pdf" --add-data "output/pdf/ArrowKeys.pdf:output/pdf" app.py
.\dist\DeskMateAssist\DeskMateAssist.exe --self-test
```

重新生成 PDF 可另装 reportlab 和 fonttools，执行 `python -m examples.print_sheet 路径/NotoSansSC-VF.ttf`。方向键练习纸使用相同方式执行 examples.key_sheet。日常使用无需安装这两个包。

## 为什么从板图开始

我们希望把说明书带到双手工作的地方。机器先把能从文件核实的尺寸、关系和位置准确显示出来，遇到缺失数据时说明边界，给人留下检查和纠错的机会。以后加入相机、自动校准或其他制造工具时，设计位置、传感器测量值和人工确认应该分别记录。

工程解析集中在 loader.py 和 easyeda.py。board.py 保存毫米坐标及原始关系。projection.py 负责平面变换与输出，rack.py 管理找料，app.py 管理操作和进度。添加新的板图格式时优先实现转换到 Board 的适配器，并用真实尺寸和端点测试。

交互参考了[投影辅助 PCB 贴片](https://www.bilibili.com/video/BV1PL1SzLEmi/)。文件处理参考 [EasyEDA 工程说明](https://github.com/easyeda/easyeda-eprj3-format) 和[公开示例](https://github.com/easyeda/easyeda-viewer)。项目未收录参考视频、第三方板图或个人工作文件。

独立应用源码采用 MIT 许可。PySide6、kiutils 和其他第三方组件沿用各自许可。
