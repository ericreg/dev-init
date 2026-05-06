uv run pyinfra boxx cachyos-rocm.py --sudo -y


apt update
apt install nvtop htop tmux rsync -y
curl -LsSf https://astral.sh/uv/install.sh | sh
source $HOME/.local/bin/env

ln -s /workspace ~/shared
cat ~/.ssh/id_rsa.pub
git clone git@github.com:dsgt-arc/ImageCLEFmedGANs-2026.git

cd ~/ImageCLEFmedGANs-2026
# git checkout submission/encoders
ln -sf pyproject.cuda.toml pyproject.toml
uv sync
make submission

find . -maxdepth 1 -type d -name "epoch-*" | awk -F'-' '$2 < 5' | xargs echo


uv run aws s3 cp --region eu-ro-1 --endpoint-url https://s3api-eu-ro-1.runpod.io s3://0dmssbs7hr/fm-unet-all --recursive 

uv run python load_model.py train --config configs/fm-unet.yml --num-gpu 2