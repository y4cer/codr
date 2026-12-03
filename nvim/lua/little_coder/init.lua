-- No text, key values, filenames, or diagnostics leave Neovim.
local M = {}
local uv = vim.uv or vim.loop
local ns = vim.api.nvim_create_namespace('little_coder')
local timer, pipe, group
local pending = { keys = 0, saves = 0 }
local enabled, connected, connecting = false, false, false
local generation = 0

local function close(handle)
  if handle and not handle:is_closing() then handle:close() end
end

local function eligible()
  return vim.bo.buftype == '' and vim.bo.modifiable
end

local function default_socket()
  local runtime = vim.env.XDG_RUNTIME_DIR
  if not runtime or runtime == '' then runtime = '/tmp' end
  return runtime .. '/little-coder-' .. uv.getuid() .. '/activity.sock'
end

function M.stop()
  generation = generation + 1
  enabled, connected, connecting = false, false, false
  vim.on_key(nil, ns)
  if timer then timer:stop(); close(timer); timer = nil end
  close(pipe); pipe = nil
  if group then vim.api.nvim_del_augroup_by_id(group); group = nil end
  pending = { keys = 0, saves = 0 }
end

function M.setup(opts)
  M.stop()
  opts = opts or {}
  local path = opts.socket or default_socket()
  local epoch = generation
  enabled = true

  -- The callback deliberately has no arguments: actual key values are not read.
  vim.on_key(function()
    if enabled and eligible() then pending.keys = math.min(1000, pending.keys + 1) end
  end, ns)
  group = vim.api.nvim_create_augroup('LittleCoder', { clear = true })
  vim.api.nvim_create_autocmd('BufWritePost', {
    group = group,
    callback = function()
      if enabled and eligible() then pending.saves = math.min(100, pending.saves + 1) end
    end,
  })
  vim.api.nvim_create_autocmd('VimLeavePre', { group = group, callback = M.stop })
  vim.api.nvim_create_user_command('LittleCoderStop', M.stop, { desc = 'Stop companion activity' })
  vim.api.nvim_create_user_command('LittleCoderStart', function() M.setup(opts) end,
    { desc = 'Start companion activity' })
  vim.api.nvim_create_user_command('LittleCoderStatus', function()
    vim.notify('Little Coder: ' .. (not enabled and 'stopped' or connected and 'connected' or 'waiting for app'))
  end, { desc = 'Show companion connection' })

  local function disconnect(client)
    close(client)
    if epoch == generation and pipe == client then
      pipe = nil
      connected, connecting = false, false
    end
  end

  local retry_at, sent_at = 0, 0
  timer = uv.new_timer()
  timer:start(0, 33, vim.schedule_wrap(function()
    if epoch ~= generation or not enabled then return end
    if not connected then
      -- Drop offline counts: reconnecting must not award time for an old session.
      pending = { keys = 0, saves = 0 }
      if connecting or uv.now() < retry_at then return end
      retry_at = uv.now() + 1000
      connecting = true
      local client = uv.new_pipe(false)
      pipe = client
      client:connect(path, function(err)
        if err or epoch ~= generation then disconnect(client); return end
        connecting, connected = false, true
        client:read_start(function(read_err, data)
          if read_err or not data then disconnect(client) end
        end)
      end)
      return
    end
    if pending.keys == 0 and pending.saves == 0 and uv.now() - sent_at < 1000 then return end
    sent_at = uv.now()
    local event = { v = 1, keys = pending.keys, saves = pending.saves }
    pending = { keys = 0, saves = 0 }
    local client = pipe
    client:write(vim.json.encode(event) .. '\n', function(err)
      if err then disconnect(client) end
    end)
  end))
end

return M
