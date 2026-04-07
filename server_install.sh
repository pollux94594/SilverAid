#!/bin/bash
cd /tmp
wget -q https://dl.google.com/linux/direct/google-chrome-stable_current_x86_64.rpm
sudo dnf install -y google-chrome-stable_current_x86_64.rpm
google-chrome --version
rm -f google-chrome-stable_current_x86_64.rpm
