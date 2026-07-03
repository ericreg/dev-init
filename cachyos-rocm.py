from io import StringIO

from pyinfra.operations import pacman, files, server

USER = "eric"
NFS_HOST = "10.0.0.38"

def add_users(users: list[str], groups: list[str] | None = None, copy_from: str | None = None):
    for user in users:
        server.shell(
            name=f"Create {user} if not exists",
            commands=[f"id -u {user} &>/dev/null || useradd -m {user}"],
        )
        if copy_from:
            server.shell(
                name=f"Add {user} to same groups as {copy_from}",
                commands=[f"usermod -aG $(id -nG {copy_from} | tr ' ' ',') {user}"],
            )
        elif groups:
            groups_str = ",".join(groups)
            server.shell(
                name=f"Add {user} to groups: {groups_str}",
                commands=[f"usermod -aG {groups_str} {user}"],
            )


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
        name="Configure udev rule for shared automounts of USB drives under /media",
        # Only tag USB-attached filesystems as auto-mountable / non-system.
        # Internal HDDs are handled by fstab in setup_server_mounts() and must
        # NOT be picked up by udisks/udiskie, so we match ID_BUS=="usb" only.
        src=StringIO(
            'SUBSYSTEM=="block", ENV{ID_FS_USAGE}=="filesystem", ENV{ID_BUS}=="usb", '
            'ENV{UDISKS_FILESYSTEM_SHARED}="1", ENV{UDISKS_SYSTEM}="0", ENV{UDISKS_AUTO}="1"'
        ),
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
    files.directory(
        name="Create udiskie config directory",
        path=f"/home/{USER}/.config/udiskie",
        user=USER,
        group=USER,
    )
    files.template(
        name="Configure udiskie to automount USB/removable drives only",
        src=StringIO("\n".join([
            "program_options:",
            "  automount: true",
            "device_config:",
            # Never touch internal disks (fstab-managed HDDs) - match first.
            "  - is_systeminternal: true",
            "    ignore: true",
            # Automount external/removable USB filesystems.
            "  - is_filesystem: true",
            "    is_systeminternal: false",
            "    ignore: false",
            "    automount: true",
        ])),
        dest=f"/home/{USER}/.config/udiskie/config.yml",
        user=USER,
        group=USER,
        mode="644",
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
            "ExecStartPost=/usr/bin/udiskie-mount --all",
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


    # Set environment variables for systemd user services
    # to access the correct DBus session and XDG runtime directory
    user_runtime_dir = f"/run/user/$(id -u {USER})"
    user_systemd_env = (
        f"XDG_RUNTIME_DIR={user_runtime_dir} "
        f"DBUS_SESSION_BUS_ADDRESS=unix:path={user_runtime_dir}/bus"
    )

    server.shell(
        name="Reload udev rules for udiskie automount hints",
        commands=[
            "udevadm control --reload-rules",
            "udevadm trigger --subsystem-match=block --action=add",
        ],
    )

    server.shell(
        name="Enable udiskie systemd user service",
        commands=[
            f"{user_systemd_env} systemctl --user daemon-reload",
            f"{user_systemd_env} systemctl --user enable udiskie.service",
            f"{user_systemd_env} systemctl --user restart udiskie.service",
        ],
        _su_user=USER,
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


def setup_server_mounts():
    drives = [
        ("738cd788-48b3-4372-81f3-581a1add9865", "/mnt/media", "btrfs"),
        ("70a2ee38-3c04-47f5-b6cd-ab83a79aa68c", "/mnt/extra", "btrfs"),
        ("72066446-dbbb-4a75-8520-592779417082", "/mnt/shared", "btrfs"),
    ]
    options = "defaults,noatime,nofail,x-systemd.device-timeout=5s"

    for _, mountpoint, _ in drives:
        files.directory(
            name=f"Create {mountpoint} mount point",
            path=mountpoint,
            user="root",
            group="root",
        )

    for uuid, mountpoint, fstype in drives:
        files.line(
            name=f"Add fstab entry for {mountpoint}",
            path="/etc/fstab",
            line=rf"^UUID={uuid}\s+.*$",
            replace=f"UUID={uuid}\t{mountpoint}\t{fstype}\t{options}\t0\t0",
            ensure_newline=True,
        )

    server.shell(
        name="Reload systemd and mount all fstab entries",
        commands=["systemctl daemon-reload", "mount -a"],
    )


def setup_nfs_server():
    shared_export_options = "rw,sync,no_subtree_check,all_squash,anonuid=1000,anongid=1000,insecure"
    media_export_options = (
        "rw,sync,no_subtree_check,all_squash,anonuid=1000,anongid=1000,insecure,crossmnt"
    )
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
    files.directory(
        name="Create NFS exports.d directory",
        path="/etc/exports.d",
        user="root",
        group="root",
    )
    files.put(
        name="Manage NFS exports in dedicated exports.d file",
        src=StringIO(
            "\n".join(
                [
                    f"/srv/nfs/shared *({shared_export_options})",
                    f"/mnt *({media_export_options})",
                ]
            )
            + "\n"
        ),
        dest="/etc/exports.d/nfs-shared.exports",
        user="root",
        group="root",
        mode="644",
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
    nfs_mount_options = "noauto,x-systemd.automount,x-systemd.idle-timeout=1min,rw,soft,intr,tcp,_netdev"
    pacman.packages(
        name="Install NFS utils",
        packages=["nfs-utils"],
    )
    files.line(
        name="Remove legacy NFS client shared fstab entry",
        path="/etc/fstab",
        line=rf"^{NFS_HOST}:/srv/nfs/shared\s+/mnt/shared\s+.*$",
        present=False,
    )
    files.line(
        name="Remove legacy NFS client anime fstab entry",
        path="/etc/fstab",
        line=rf"^{NFS_HOST}:/media/anime\s+/mnt/anime\s+.*$",
        present=False,
    )
    files.directory(
        name="Create /mnt/media mount point",
        path="/mnt/media",
        user="root",
        group="root",
    )
    files.line(
        name="Add NFS client media fstab entry",
        path="/etc/fstab",
        line=rf"^{NFS_HOST}:/mnt\s+/mnt/media\s+.*$",
        replace=f"{NFS_HOST}:/mnt\t/mnt/media\tnfs\t{nfs_mount_options}\t0\t0",
        ensure_newline=True,
    )
    server.shell(
        name="Reload systemd daemon for fstab changes",
        commands=["systemctl daemon-reload"],
    )
    files.link(
        name="Symlink ~/media to /mnt/media",
        path=f"/home/{USER}/media",
        target="/mnt/media",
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

def setup_docker():
    pacman.packages(
        name="Install Docker",
        packages=["docker", "docker-compose"],
    )
    server.shell(
        name="Enable Docker service",
        commands=["systemctl enable --now docker"],
    )
    add_users(users=[USER], groups=["docker"])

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
    setup_udisks2()
    # setup_docker()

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
    setup_server_mounts()
    setup_nfs_server()
    # setup_nfs_client()

    # add_users(
    #     users=["allisu"],
    #     copy_from=USER,
    # )

    cleanup()


main()
