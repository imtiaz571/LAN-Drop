# LAN Drop

Send files directly to one or more computers over Wi-Fi or Ethernet. LAN Drop discovers nearby devices automatically and asks recipients to approve each file. No internet required.

**Use a trusted network.** LAN Drop broadcasts your nickname and sends files without encryption or identity verification. Only accept files you expect.

![LAN Drop showing nearby computers and a file transfer at 64%](docs/screenshot.png)

*The screenshot uses sample device names and transfer data.*

## Send your first file

1. Connect both computers to the same Wi-Fi or Ethernet network. Open LAN Drop on each computer. If you need to install it, see [Installation](#installation).
2. Under **Online nearby**, select one or more recipients or click **Select all**.
3. Drag files into the window or click **Choose files**. Review the list, then click **Send file** or **Send files**.
4. On each receiving computer, check the sender, IP address, filename and size. Click **Accept** or **Reject** within 60 seconds for each file.
5. Click **Received files** to open the destination folder. LAN Drop saves files in `received/` beside the executable or `main.py`. If `photo.jpg` already exists, the next copy becomes `photo (1).jpg`.

You can choose files before selecting recipients. Use **Remove** or **Remove all** to change the list before sending.

### Track or cancel a transfer

**Latest transfer** shows progress and average speed in MB/s. **Cancel send** stops the entire batch, including pending approvals and queued files. Recipients keep files already saved.

Each window handles one outgoing batch or one incoming file at a time. LAN Drop can send to up to 64 computers at once, one file per recipient at a time. Rejecting a file skips only that delivery.

## Installation

### Portable Windows app (x64)

Copy `LAN Drop.exe` to a writable folder on each PC and double-click it. Python and Qt are included. Files arrive in `received\` beside the executable. Moving the executable leaves previously received files in their original folder.

### Run from source

Use Python 3.10 or newer. Download or clone the project and open a terminal in the folder containing `main.py`.

#### Windows (PowerShell)

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

#### macOS and Linux

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

On Debian or Ubuntu, install `python3-venv` if missing. PySide6 Essentials supplies the Qt desktop widgets, native drag and drop, SVG artwork rendering and animation.

### Build the Windows executable

After installing the Windows source dependencies, run these commands from the project root. The result is `dist\LAN Drop.exe`.

```powershell
.\.venv\Scripts\python.exe -m pip install "pyinstaller>=6.12,<7"
.\.venv\Scripts\python.exe -m PyInstaller --onefile --windowed --noupx --name "LAN Drop" --icon app/ui/lan-drop.ico --add-data "app/ui/lucide:app/ui/lucide" --add-data "LICENSE:." main.py
```

## How it works

### Discovery over UDP

Every 3 seconds, each app broadcasts its nickname and a random instance ID to `255.255.255.255:50000` and active interface broadcast addresses. UDP can reach nearby listeners before their addresses are known. Repeated announcements tolerate occasional packet loss. The listener ignores its own ID, records the packet's source IP and removes peers after 10 seconds of silence.

### Transfer over TCP

TCP preserves byte order and retransmits lost data. A newline ends the initial JSON header because TCP delivers a byte stream with no message boundaries. The header contains `filename`, `size` in bytes and `sender`. This lets the recipient decide before any file content travels.

```mermaid
sequenceDiagram
    participant A as PC A
    participant B as PC B
    loop Every 3 seconds
        A-->>B: UDP broadcast on 50000
        B-->>A: UDP broadcast on 50000
    end
    A->>B: Connect on TCP 50001
    A->>B: JSON header and newline
    B->>B: Show incoming file
    alt Accepted and storage available
        B->>B: Reserve a unique filename
        B->>A: Y
        loop Until declared size is reached
            A->>B: Up to 64 KiB
        end
        B->>B: Close file
        B->>A: K (saved)
    else Rejected or expired
        B->>A: N
    end
```

Each worker handles at most 65,536 file bytes per chunk, so large files need no whole-file buffer. The receiver checks free space, opens the destination exclusively and removes incomplete output after a failed stream. The sender marks success only after the final acknowledgment.

Network threads post events to a thread-safe queue. The Qt main thread drains the queue with a `QTimer` every 40 ms. Only that thread updates widgets.

## Troubleshooting

- **Firewall prompt.** Allow LAN Drop on your private network. Discovery uses UDP port 50000 and transfers use TCP port 50001.
- **Ethernet unavailable.** Connect all devices to the same Wi-Fi network or hotspot that allows devices to communicate. Old addresses expire after 10 seconds. LAN Drop groups addresses for the same app instance and tries another known address if the initial connection fails.

- **No peers appear.** Check that both machines share an IPv4 broadcast network. Guest Wi-Fi isolation, VPNs and firewall rules can block discovery.
- **Port in use.** Close any duplicate instance. If another application needs the port, change the corresponding setting in `app/config.py` on both PCs and restart.
- **Transfer stopped.** Check available disk space, folder permissions and connectivity. Hover over the failure message for details. Resend interrupted files from the beginning and keep both apps open until the transfer finishes.

## Project structure

```text
lan-drop/
├── main.py                 # Launch the desktop window
├── requirements.txt
├── README.md
├── .gitignore
├── LICENSE
├── docs/
│   └── screenshot.png
├── tests/
│   ├── test_network.py     # Local protocol and discovery tests
│   └── test_ui.py          # File selection and approval checks
└── app/
    ├── __init__.py
    ├── config.py           # Ports, timeouts, paths and colors
    ├── discovery.py        # Broadcasts and peer expiry
    ├── transfer.py         # Consent, streaming and storage
    ├── peer.py             # Peer identity and last heartbeat
    └── ui/
        ├── __init__.py     # Shared text styles
        ├── art.py          # Icons and folder illustration
        ├── lan-drop.ico    # Windows executable icon
        ├── lucide/         # Local SVGs and upstream license
        ├── main_window.py  # Layout and event queue
        ├── peer_list.py    # Nearby computers
        ├── drop_zone.py    # Desktop drops and file picker
        ├── transfer_card.py
        └── toast.py
```

## Tests

Run from the project root after installing the dependencies. On Windows, use PowerShell.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

On macOS or Linux, use the virtual environment's Python interpreter.

```sh
.venv/bin/python -m unittest discover -s tests -v
```

The tests use temporary folders, local sockets, simulated discovery packets and hidden Qt widgets. They require no second PC.

## Design credits

The light interface uses [Lucide](https://lucide.dev/) icons bundled with their [license](app/ui/lucide/LICENSE). The animated folder is drawn in Qt, inspired by [Elia’s Folder Open Interaction](https://recent.design/i/2hd43zq-folder-open-interaction). Hover over the drop zone or drag in a file to open the folder. The app loads all artwork locally.

## License

[MIT](LICENSE)
