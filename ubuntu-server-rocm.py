from io import StringIO

from pyinfra.operations import apt, files, server

USER = "eric"


def update():
    apt.update(cache_time=3600)
    apt.upgrade()
    apt.packages(
        name="Install base packages",
        packages=[
            "git",
            "lm-sensors",
            "network-manager",
            "rsync", 
            "trash-cli",
            "unzip",
        ],
    )


def install_nvtop():
    apt.packages(
        name="Install FUSE for AppImage support",
        packages=["libfuse2"],
    )
    server.shell(
        name="Install nvtop AppImage",
        commands=[
            f"mkdir -p /home/{USER}/.local/bin",
            f"curl -L https://github.com/Syllo/nvtop/releases/download/3.1.0/nvtop-x86_64.AppImage "
            f"-o /home/{USER}/.local/bin/nvtop",
            f"chmod +x /home/{USER}/.local/bin/nvtop",
            f"chown {USER}:{USER} /home/{USER}/.local/bin/nvtop",
        ],
    )


def install_rocm():
    server.shell(
        name="Create ROCm keyring directory",
        commands=["mkdir --parents --mode=0755 /etc/apt/keyrings"],
    )

    server.shell(
        name="Add ROCm GPG key",
        commands=[
            "wget https://repo.radeon.com/rocm/rocm.gpg.key -O - | "
            "gpg --dearmor | tee /etc/apt/keyrings/rocm.gpg > /dev/null"
        ],
    )
    files.put(
        name="Add amdgpu apt source",
        src=StringIO(
            "deb [arch=amd64 signed-by=/etc/apt/keyrings/rocm.gpg] "
            "https://repo.radeon.com/amdgpu/30.30.1/ubuntu noble main\n"
        ),
        dest="/etc/apt/sources.list.d/amdgpu.list",
    )

    files.put(
        name="Add ROCm apt sources",
        src=StringIO(
            "deb [arch=amd64 signed-by=/etc/apt/keyrings/rocm.gpg] "
            "https://repo.radeon.com/rocm/apt/7.2.2 noble main\n"
            "deb [arch=amd64 signed-by=/etc/apt/keyrings/rocm.gpg] "
            "https://repo.radeon.com/graphics/7.2.1/ubuntu noble main\n"
        ),
        dest="/etc/apt/sources.list.d/rocm.list",
    )

    files.put(
        name="Set ROCm pin priority",
        src=StringIO("Package: *\nPin: release o=repo.radeon.com\nPin-Priority: 600\n"),
        dest="/etc/apt/preferences.d/rocm-pin-600",
    )

    apt.update()
    apt.packages(
        name="Install amdgpu-dkms",
        packages=["amdgpu-dkms", "rocm"],
    )

    server.shell(
        name="Add user to render and video groups for ROCm access",
        commands=[f"usermod -aG render,video {USER}"],
    )


def install_docker():
    apt.packages(
        name="Install Docker prerequisites",
        packages=["ca-certificates", "curl"],
    )
    server.shell(
        name="Add Docker GPG key",
        commands=[
            "install -m 0755 -d /etc/apt/keyrings",
            "curl -fsSL https://download.docker.com/linux/ubuntu/gpg "
            "-o /etc/apt/keyrings/docker.asc",
            "chmod a+r /etc/apt/keyrings/docker.asc",
        ],
    )
    files.put(
        name="Add Docker apt source",
        src=StringIO(
            "deb [arch=amd64 signed-by=/etc/apt/keyrings/docker.asc] "
            "https://download.docker.com/linux/ubuntu noble stable\n"
        ),
        dest="/etc/apt/sources.list.d/docker.list",
    )
    apt.update()
    apt.packages(
        name="Install Docker",
        packages=[
            "docker-ce",
            "docker-ce-cli",
            "containerd.io",
            "docker-buildx-plugin",
            "docker-compose-plugin",
        ],
    )
    server.shell(
        name="Add user to docker group",
        commands=[f"usermod -aG docker {USER}"],
    )


def install_zsh():
    apt.packages(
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


def install_uv():
    server.shell(
        name="Install uv",
        commands=["curl -LsSf https://astral.sh/uv/install.sh | sh"],
        _su_user=USER,
    )


def install_rust():
    server.shell(
        name="Install rust",
        commands=[
            "curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y"
        ],
        _su_user=USER,
    )


def install_cargo_tools():
    server.shell(
        name="Install cargo tools",
        commands=[
            "cargo install --locked bat",  # better cat
            "cargo install --locked bottom",  # better top
            "cargo install --locked eza",  # better ls
            "cargo install --locked fresh-editor",  # tui vscode
            "cargo install --locked wlctl",  # wifi management
            "cargo install --locked zellij",  # better tmux
            "cargo install --locked dua-cli",  # disk usage
            "cargo install --locked disktui",  # 
        ],
        _su_user=USER,
    )


def install_zerotier():
    server.shell(
        name="Install ZeroTier",
        commands=["curl -s https://install.zerotier.com | bash"],
    )

def install_ollama():
    server.shell(
        name="Install Ollama",
        commands=["curl -fsSL https://ollama.com/install.sh | sh"],
    )

def cleanup():
    server.shell(
        name="Autoremove unused packages",
        commands=["apt autoremove -y"],
    )

def main():
    # update()
    # install_rocm()
    # install_docker()
    # install_zsh()
    # install_uv()
    # install_rust()
    # install_nvtop()
    # install_zerotier()
    # install_cargo_tools()
    install_ollama()
    # cleanup()


main()
