"""Check the optional editor source using a real, clean headless Neovim."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from little_coder.ipc import ActivityServer
from little_coder.model import Game

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as folder:
    folder = Path(folder)
    script = folder / "check.lua"
    script.write_text('''
vim.opt.runtimepath:append(vim.env.LITTLE_CODER_NVIM_PATH)
local companion = require('little_coder')
companion.setup({ socket = vim.env.LITTLE_CODER_TEST_SOCKET })
vim.cmd('enew')
vim.wait(1300, function() return false end, 50)
local keys = vim.api.nvim_replace_termcodes('iprivate-test-text<Esc>', true, false, true)
vim.api.nvim_feedkeys(keys, 'xt', false)
vim.cmd('write ' .. vim.fn.fnameescape(vim.env.LITTLE_CODER_TEST_FILE))
vim.wait(1200, function() return false end, 50)
companion.stop()
''')
    path = folder / "activity.sock"
    with ActivityServer(path) as server:
        env = dict(os.environ, LITTLE_CODER_NVIM_PATH=str(root / "nvim"),
                   LITTLE_CODER_TEST_SOCKET=str(path), LITTLE_CODER_TEST_FILE=str(folder / "code.txt"))
        subprocess.run(["nvim", "--headless", "-u", "NONE", "-i", "NONE", "-n", "-l", str(script)],
                       env=env, check=True, timeout=10, capture_output=True)
        game = Game()
        server.drain(game)
        assert game.state.keys > 0, "No real Neovim key activity received"
        assert game.state.saves == 1, game.state.saves
        assert (folder / "code.txt").read_text().strip() == "private-test-text"
print("PASS: real Neovim input and save reach the optional local source")
