# WeChat Hide

macOS 微信隐私守护：摄像头检测到**只有本人**时微信可用；出现**其他人脸**或本人离开时，自动隐藏微信。

## 系统要求

| 项目 | 要求 |
|------|------|
| 系统 | **仅 macOS**，建议 **macOS 12 Monterey 及以上**（已在较新版本验证） |
| 芯片 / CPU | **推荐 Apple Silicon**（M1 / M2 / M3 / M4 等 `arm64`） |
| Intel Mac | 可用双击 `启动 WeChat Hide.command` 运行（需本机 Python）；内置 `WeChatHide.app` 为 **arm64**，不支持 Intel |
| Python | **3.9 及以上**（首次启动可自动创建虚拟环境并装依赖） |
| 其他 | 已安装 [微信 for Mac](https://mac.weixin.qq.com/)，并具备摄像头 |

不支持 Windows / Linux（当前版本）。

## 新电脑怎么用（自动安装依赖）

1. 把整个 `wechat-hide` 文件夹拷到新电脑，或：
   ```bash
   git clone https://github.com/2future/wechat-hide.git
   ```
2. 双击 **`启动 WeChat Hide.command`**
3. 首次运行会自动：
   - 创建 `.venv` 虚拟环境
   - 安装依赖
   - 下载人脸检测模型
   - 打开程序窗口

之后再打开会直接启动，一般不用再敲命令。

> 若提示没有 Python：请先安装 [Python 3](https://www.python.org/downloads/macos/)，或执行 `xcode-select --install`。

## 使用说明

1. 打开软件后，按提示 **录入本人人脸**
2. 点击绿色按钮 **开始守护**
3. 守护中：
   - 只有本人 → 微信可用
   - 出现其他人 / 离开摄像头 → 自动隐藏微信
4. 关闭窗口即退出（退出时会尝试恢复微信显示）

也可双击 `打开WeChatHide.app` / `WeChatHide.app`（必须放在项目文件夹内；Apple Silicon 更稳妥）。

## 权限（首次必开）

系统设置 → 隐私与安全性：

1. **摄像头**：允许「终端」（或你用来启动的应用）
2. **辅助功能**：允许「终端」/ Python（用于隐藏微信窗口）
3. 若弹窗询问能否控制 System Events / 微信 → 点允许

## 策略

| 画面情况 | 行为 |
|---------|------|
| 仅本人 | 显示 / 解锁微信 |
| ≥ 2 张人脸 | 隐藏微信 |
| 仅陌生人 | 隐藏微信 |
| 无人脸约 0.2 秒 | 隐藏微信 |

## 隐私说明

- 人脸特征保存在本地：`data/owner.json`
- **不会上传**到 GitHub 或网络（已在 `.gitignore` 中忽略）
- 换电脑需重新录入人脸

## 手动安装（可选）

```bash
cd wechat-hide
./bootstrap.sh setup   # 只准备环境与依赖
./bootstrap.sh run     # 启动
```

日志：`data/bootstrap.log`、`data/app.log`

## 常见问题

**推送 GitHub 失败 / Empty reply from server**  
多半是网络访问不了 GitHub，请开代理/VPN 后再 `git push`。

**摄像头黑屏**  
给「终端」打开摄像头权限后重启程序。

**隐藏微信无效**  
给「终端」打开辅助功能权限，并允许控制微信。
