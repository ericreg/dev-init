from io import StringIO

from pyinfra.operations import pacman, files, server

USER = "eric"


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
            "impala", # wifi tui
            "lm_sensors",     # package name is lm_sensors on Arch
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
        ],
        _su_user=USER,
    )


def install_zerotier():
    pacman.packages(
        name="Install ZeroTier",
        packages=["zerotier-one"],
    )
    server.shell(
        name="Enable ZeroTier service",
        commands=["systemctl enable --now zerotier-one"],
    )


def install_ollama():
    pacman.packages(
        name="Install Ollama",
        packages=["ollama"],
    )
    server.shell(
        name="Enable Ollama service",
        commands=["systemctl enable --now ollama"],
    )


def setup_udisks2():
    pacman.packages(
        name="Install udisks2 and udiskie",
        packages=["udisks2", "udiskie"],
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
            "After=network.target",
            "",
            "[Service]",
            "ExecStart=/usr/bin/udiskie --automount --no-tray --no-notify --filters=none",
            "Restart=always",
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
            "systemctl --user daemon-reload",
            "systemctl --user enable --now udiskie.service",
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
    server.shell(
        name="Enable Ollama service",
        commands=["systemctl enable --now ollama"],
    )

    # enable firewall rules for Ollama
    server.shell(
        name="Allow Ollama ports through firewall",
        commands=[
            "ufw allow 11434/tcp", # Ollama API
        ],
    )


def main():
    install_rust()
    install_packages()
    install_ollama()
    install_rocm()
    install_zerotier()
    setup_udisks2()
    cleanup()

main()