from io import StringIO

from pyinfra.operations import pacman, files, server

USER = "eric"
NFS_HOST = "10.0.0.38"

def update():
    # update
    pacman.update()

def install_rocm():
    # CachyOS/Arch handles ROCm natively. No keyrings or apt sources required.
    pacman.packages(
        name="Install ROCm stack",
        packages=[
            "rocm-hip-sdk",
            "rocm-opencl-sdk",
            "rocminfo",
        ],
    )
    server.shell(
        name="Add user to render and video groups for ROCm access",
        commands=[f"usermod -aG render,video {USER}"],
    )


def install_cuda():
    # CachyOS/Arch provides CUDA via the official repos/AUR.
    pacman.packages(
        name="Install CUDA stack",
        packages=[
            "cuda",
            "cudnn",
        ],
    )
    server.shell(
        name="Add user to render and video groups for CUDA access",
        commands=[f"usermod -aG render,video {USER}"],
    )


def install_zsh():
    pacman.packages(
        name="Install zsh",
        packages=["zsh"],
    )
    server.shell(
        name="Set zsh as default shell",
        commands=["chsh -s $(which zsh) $SUDO_USER"],
    )
    files.put(
        name="Copy zshrc",
        src="zshrc",
        dest=f"/home/{USER}/.zshrc",
        user=USER,
        group=USER,
    )


def install_rust():
    # Install rustup via pacman, then set default toolchain
    pacman.packages(
        name="Install rustup",
        packages=["rustup"],
    )
    server.shell(
        name="Initialize rust toolchain",
        commands=["rustup default stable"],
        _su_user=USER,
    )


def install_packages():

    pacman.packages(
        name="Install standard Rust tools via pacman",
        packages=[
            "bat", # better cat
            "bottom", # system monitor like top
            "dua-cli", # disk usage analyzer
            "eza", # better ls
            "git",
            "lm_sensors", # hardware monitoring
            "networkmanager", # network management
            "nvtop", # gpu monitoring
            "rsync", 
            "trash-cli",
            "unzip",
            "uv", # universal version manager
            "zellij", # better tmux
            "zoxide", # better cd with fuzzy finding
        ],
    )

    # Compile only the tools that are not standard packages
    server.shell(
        name="Install specialized cargo tools",
        commands=[
            "cargo install --locked disktui", # gparted tui
            "cargo install wlctl", # impala for network management
        ],
        _su_user=USER,
    )




def setup_networkmanager():
    files.template(
        name="Configure polkit rules for NetworkManager (network group)",
        src=StringIO("\n".join([
            "polkit.addRule(function(action, subject) {",
            '    if (action.id.indexOf("org.freedesktop.NetworkManager.") == 0 &&',
            '        subject.isInGroup("network")) {',
            "        return polkit.Result.YES;",
            "    }",
            "});",
        ])),
        dest="/etc/polkit-1/rules.d/50-org.freedesktop.NetworkManager.rules",
        user="root",
        group="root",
        mode="644",
    )
    server.shell(
        name="Add user to network group",
        commands=[f"gpasswd -a {USER} network"],
    )


def install_tailscale():
    pacman.packages(
        name="Install Tailscale",
        packages=["tailscale"],
    )
    server.shell(
        name="Enable Tailscale service",
        commands=["systemctl enable --now tailscaled"],
    )


def setup_udisks2():
    pacman.packages(
        name="Install udisks2 and udiskie",
        packages=["udisks2", "udiskie"],
    )
    files.directory(
        name="Create media mount point",
        path="/media",
        user="root",
        group="root",
    )

    files.template(
        name="Configure udev rule to mount to /media instead of /run/media",
        src=StringIO('ENV{ID_FS_USAGE}=="filesystem", ENV{UDISKS_FILESYSTEM_SHARED}="1"'),
        dest="/etc/udev/rules.d/99-udisks2.rules",
        user="root",
        group="root",
        mode="644",
    )
    files.template(
        name="Configure polkit rules for udisks2 (wheel group)",
        src=StringIO("\n".join([
            "polkit.addRule(function(action, subject) {",
            '    if (action.id.indexOf("org.freedesktop.udisks2.") === 0 &&',
            '        subject.isInGroup("wheel")) {',
            "        return polkit.Result.YES;",
            "    }",
            "});",
        ])),
        dest="/etc/polkit-1/rules.d/10-udisks2.rules",
        user="root",
        group="root",
        mode="644",
    )
    files.directory(
        name="Create systemd user service directory",
        path=f"/home/{USER}/.config/systemd/user",
        user=USER,
        group=USER,
    )
    files.template(
        name="Create udiskie systemd user service",
        src=StringIO("\n".join([
            "[Unit]",
            "Description=udiskie automounter",
            "After=dbus.socket",
            "Requires=dbus.socket",
            "",
            "[Service]",
            "ExecStart=/usr/bin/udiskie --automount --no-tray --no-notify",
            "Restart=on-failure",
            "RestartSec=5",
            "",
            "[Install]",
            "WantedBy=default.target",
        ])),
        dest=f"/home/{USER}/.config/systemd/user/udiskie.service",
        user=USER,
        group=USER,
        mode="644",
    )
    server.shell(
        name="Enable udiskie systemd user service",
        commands=[
            f"XDG_RUNTIME_DIR=/run/user/$(id -u {USER}) DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u {USER})/bus systemctl --user -M {USER}@ daemon-reload",
            f"XDG_RUNTIME_DIR=/run/user/$(id -u {USER}) DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u {USER})/bus systemctl --user -M {USER}@ enable --now udiskie.service",
        ],
    )


def setup_adios_scheduler():
    files.template(
        name="Configure ADIOS I/O scheduler via udev rules",
        src=StringIO("\n".join([
            "# HDD",
            'ACTION=="add|change", KERNEL=="sd[a-z]*", ATTR{queue/rotational}=="1", \\',
            '    ATTR{queue/scheduler}="bfq"',
            "",
            "# SSD",
            'ACTION=="add|change", KERNEL=="sd[a-z]*|mmcblk[0-9]*", ATTR{queue/rotational}=="0", \\',
            '    ATTR{queue/scheduler}="adios"',
            "",
            "# NVMe SSD",
            'ACTION=="add|change", KERNEL=="nvme[0-9]*", ATTR{queue/rotational}=="0", \\',
            '    ATTR{queue/scheduler}="adios"',
        ])),
        dest="/etc/udev/rules.d/60-ioschedulers.rules",
    )
    server.shell(
        name="Reload udev rules to apply ADIOS scheduler",
        commands=[
            "udevadm control --reload-rules",
            "udevadm trigger",
        ],
    )


def setup_nfs_server():
    pacman.packages(
        name="Install NFS utils",
        packages=["nfs-utils", "cronie"],
    )
    server.shell(
        name="Enable NFS server",
        commands=["systemctl enable --now nfs-server"],
    )
    server.shell(
        name="Enable cronie",
        commands=["systemctl enable --now cronie"],
    )
    files.directory(
        name="Create NFS shared directory",
        path="/srv/nfs/shared",
        user=USER,
        group=USER,
    )
    server.shell(
        name="Add NFS export",
        commands=[
            "grep -qxF '/srv/nfs/shared *(rw,sync,no_subtree_check,all_squash,anonuid=1000,anongid=1000,insecure)' /etc/exports "
            "|| echo '/srv/nfs/shared *(rw,sync,no_subtree_check,all_squash,anonuid=1000,anongid=1000,insecure)' >> /etc/exports"
        ],
    )
    files.link(
        name="Symlink ~/shared to /srv/nfs/shared",
        path=f"/home/{USER}/shared",
        target="/srv/nfs/shared",
        user=USER,
        group=USER,
    )
    server.shell(
        name="Export NFS shares",
        commands=["exportfs -arv"],
    )
    server.shell(
        name="Allow NFS ports through firewall",
        commands=[
            "ufw allow nfs",
            "ufw allow 111",
            "ufw allow 20048/tcp",
            "ufw allow 20048/udp",
            "ufw allow 32765:32768/tcp",
            "ufw allow 32765:32768/udp",
            "ufw reload",
        ],
    )
    files.put(
        name="Add cron job to clean macOS dot-underscore files from NFS share",
        src=StringIO("*/5 * * * * root find /srv/nfs/shared -name '._*' -delete\n"),
        dest="/etc/cron.d/nfs-clean-macos",
        user="root",
        group="root",
        mode="644",
    )


def setup_nfs_client():
    pacman.packages(
        name="Install NFS utils",
        packages=["nfs-utils"],
    )
    files.directory(
        name="Create /mnt/shared mount point",
        path="/mnt/shared",
        user="root",
        group="root",
    )
    files.line(
        name="Add NFS client fstab entry",
        path="/etc/fstab",
        line=f"{NFS_HOST}:/srv/nfs/shared\t/mnt/shared\tnfs\tnoauto,x-systemd.automount,x-systemd.idle-timeout=1min,rw,soft,intr,tcp,_netdev\t0\t0",
        present=True,
    )
    server.shell(
        name="Reload systemd daemon for fstab changes",
        commands=["systemctl daemon-reload"],
    )
    files.link(
        name="Symlink ~/shared to /mnt/shared",
        path=f"/home/{USER}/shared",
        target="/mnt/shared",
        user=USER,
        group=USER,
    )


def cleanup():
    server.shell(
        name="Remove orphaned packages and clear cache",
        commands=[
            "pacman -Rns $(pacman -Qdtq) --noconfirm || true",
            "pacman -Sc --noconfirm"
        ],
    )

def install_ollama():
    pacman.packages(
        name="Install Ollama",
        packages=["ollama-rocm"],
    )
    files.put(
        name="Configure Ollama service environment",
        src=StringIO("[Service]\nEnvironment=\"OLLAMA_HOST=0.0.0.0\"\n"),
        dest="/etc/systemd/system/ollama.service.d/override.conf",
        create_remote_dir=True,
    )
    server.shell(
        name="Enable Ollama service",
        commands=["systemctl daemon-reload", "systemctl enable --now ollama"],
    )

    # enable firewall rules for Ollama
    server.shell(
        name="Allow Ollama ports through firewall",
        commands=[
            "ufw allow 11434/tcp", # Ollama API
        ],
    )


def setup_lid_ignore():
    files.template(
        name="Create logind drop-in to ignore lid switch",
        src=StringIO("\n".join([
            "[Login]",
            "HandleLidSwitch=ignore",
            "HandleLidSwitchExternalPower=ignore",
            "HandleLidSwitchDocked=ignore",
            "LidSwitchIgnoreInhibited=no",
        ])),
        dest="/etc/systemd/logind.conf.d/lid-ignore.conf",
        user="root",
        group="root",
        mode="644",
        create_remote_dir=True,
    )
    server.shell(
        name="Restart systemd-logind to apply lid settings",
        commands=["systemctl restart systemd-logind"],
    )

def main():

    # core
    update()
    # install_rust()
    # install_packages()
    # install_zsh()
    # setup_adios_scheduler()
    # setup_udisks2()

    # gpu
    # install_cuda()
    # install_rocm()
    # install_ollama()

    # wifi
    # setup_networkmanager()
    
    # laptop
    # setup_lid_ignore()
    
    # server
    # TODO: Have each function return post install instructions to run on the client, e.g. "Add user to network group and reboot for NetworkManager access"
    # install_tailscale()
    setup_nfs_server()
    # setup_nfs_client()

    cleanup()

    

main()