--!strict
-- TTGK evidence: docs/research/nicehck-pureaural.md and the bundled adapter.
local PEQ = "audio.eq.peq"
local FIRMWARE = "device.firmware_version"
local PEQ_PRESET_INDEX = "setting.peq_preset_index"
local REPORT = 0x4b
local READ, WRITE = 0x80, 0x01
local EQ, DAC, VERSION = 0x09, 0x03, 0x0c
local PEAK = 2
local SAMPLE_RATE = 96000

type Retry = { used: boolean, available: boolean }

local function exchange(hid: HidHandle, opcode: number, index: number?, retry: Retry?): buffer
    local request = buffer.fromstring(if index == nil then string.char(REPORT, READ, opcode)
        else string.char(REPORT, READ, opcode, 0, 0, index))
    local function matches(reply: buffer): boolean
        return buffer.len(reply) == 64
            and buffer.readu8(reply, 0) == REPORT
            and buffer.readu8(reply, 1) == READ
            and buffer.readu8(reply, 2) == opcode
            and (index == nil or buffer.readu8(reply, 5) == index)
    end
    local tryQuery = hid.try_query
    if retry ~= nil and retry.available and tryQuery ~= nil then
        local reply = tryQuery(request, matches)
        if reply ~= nil then
            return reply
        end
        retry.used = true
        retry.available = false
        return hid.query(request, matches)
    end
    return hid.query(request, matches)
end

local function firmware(hid: HidHandle): string
    local report = exchange(hid, VERSION, nil, nil)
    local declared = buffer.readu8(report, 3)
    if declared > 60 then
        rigpanel.err("invalid_response")
    end
    local version = buffer.readstring(report, 4, if declared == 0 then 60 else declared)
    local nul = string.find(version, "\0", 1, true)
    if nul then
        version = string.sub(version, 1, nul - 1)
    elseif declared == 0 then
        rigpanel.err("invalid_response")
    end
    if #version > 32 or not string.match(version, "^%d[%d%.]*$") or string.sub(version, -1) == "."
        or string.find(version, "..", 1, true)
    then
        rigpanel.err("invalid_response")
    end
    return version
end

local function dac(hid: HidHandle, retry: Retry?): number
    local report = exchange(hid, DAC, nil, retry)
    local gain = buffer.readi16(report, 4) / 256
    if buffer.readu8(report, 3) ~= 2 or gain % 1 ~= 0 or gain < -12 or gain > 8 then
        rigpanel.err("invalid_response")
    end
    return gain
end

local function centi(raw: number): number
    return math.sign(raw) * math.floor((math.abs(raw) * 100 + 128) / 256)
end

local function q8(value: number): number
    return math.floor((value * 256 + 50) / 100)
end

local function bandReport(band: RigPanelEqBand, index: number, offset: number, preset: number): buffer
    local report = buffer.create(37)
    buffer.writestring(report, 0, string.char(REPORT, WRITE, EQ, 33, 0, index))
    for i, word in ipairs(rigpanel.dsp.peaking_biquad_q2_30(band, SAMPLE_RATE)) do
        buffer.writei32(report, 8 + (i - 1) * 4, word)
    end
    buffer.writeu16(report, 28, band.frequency_hz)
    buffer.writei16(report, 30, q8(band.q_centi))
    buffer.writei16(report, 32, q8(band.gain_cdb))
    buffer.writeu8(report, 34, PEAK)
    buffer.writei8(report, 35, offset)
    buffer.writeu8(report, 36, preset)
    return report
end

local function bandReply(hid: HidHandle, band: number, retry: Retry?): buffer
    local reply = exchange(hid, EQ, band, retry)
    if buffer.readu8(reply, 3) ~= 0 then
        rigpanel.err("invalid_response")
    end
    return reply
end

local function presetIndex(hid: HidHandle): number
    local preset = buffer.readu8(bandReply(hid, 0, nil), 36)
    for i = 1, 9 do
        if buffer.readu8(bandReply(hid, i, nil), 36) ~= preset then
            rigpanel.err("invalid_response")
        end
    end
    return preset
end

local function snapshot(hid: HidHandle, retry: Retry?): (RigPanelEqCurve, number, string)
    local index, offset: number? = nil, nil
    local bands, raw = {}, {}
    for i = 0, 9 do
        local reply = bandReply(hid, i, retry)
        local preset, gain = buffer.readu8(reply, 36), buffer.readi8(reply, 35)
        if (index ~= nil and preset ~= index)
            or (offset ~= nil and gain ~= offset)
        then
            rigpanel.err("invalid_response")
        end
        local band = {
            frequency_hz = buffer.readu16(reply, 28),
            gain_cdb = centi(buffer.readi16(reply, 32)),
            q_centi = centi(buffer.readi16(reply, 30)),
        }
        local filter = buffer.readstring(reply, 8, 29)
        local reconstructed = bandReport(band, i, gain, preset)
        if filter ~= buffer.readstring(reconstructed, 8, 29) then
            rigpanel.err("invalid_response")
        end
        index, offset = preset, gain
        bands[i + 1], raw[i + 1] = band, filter
    end
    local preamp = dac(hid, retry)
    if preamp ~= offset or index == nil then
        rigpanel.err("invalid_response")
    end
    return { bands = bands, preamp_db = preamp }, index, table.concat(raw)
end

local function read(hid: HidHandle, key: string): (RigPanelValue, RigPanelReadContext?)
    if key == FIRMWARE then
        return firmware(hid), nil
    elseif key == PEQ_PRESET_INDEX then
        return presetIndex(hid), nil
    elseif key ~= PEQ then
        rigpanel.err("unsupported_capability")
    end
    local retry = { available = true, used = false }
    local curve, preset, raw = snapshot(hid, retry)
    if retry.used then
        local repeated, repeatedPreset, repeatedRaw = snapshot(hid, nil)
        if repeated.preamp_db ~= curve.preamp_db or repeatedPreset ~= preset or repeatedRaw ~= raw then
            rigpanel.err("invalid_response")
        end
    end
    return curve, preset
end

local function encode(key: string, value: RigPanelSettingValue, context: RigPanelReadContext?): { RigPanelPlannedReport }
    if key ~= PEQ or type(value) ~= "table" or type(context) ~= "number"
        or context < 0 or context > 255 or context % 1 ~= 0
    then
        rigpanel.err("unsafe_write")
    end
    local frames = {}
    for i, band in ipairs(value.bands) do
        frames[i] = { report = bandReport(band, i - 1, value.preamp_db, context), after_ms = 20 }
    end
    frames[11] = { report = buffer.fromstring("\x4b\x01\x0a\x04\x00\x00\xff\xff"), after_ms = 20 }
    frames[12] = { report = buffer.fromstring("\x4b\x01\x01"), after_ms = 20 }
    local gain = buffer.fromstring("\x4b\x01\x03\x02\x00\x00")
    buffer.writei16(gain, 4, value.preamp_db * 256)
    frames[13] = { report = gain, after_ms = 20 }
    frames[14] = buffer.fromstring("\x4b\x01\x04")
    return frames
end

local function write(hid: HidHandle, key: string, _value: RigPanelSettingValue, frames: { buffer })
    if key ~= PEQ or #frames ~= 14 then
        rigpanel.err("unsafe_write")
    end
    for i = 1, 12 do
        hid.send(frames[i])
    end
    local retry = { available = true, used = false }
    local ready = dac(hid, retry)
    if retry.used and dac(hid, nil) ~= ready then
        rigpanel.err("invalid_response")
    end
    hid.send(frames[13])
    hid.send(frames[14])
end

return {
    inspect = firmware,
    check_write_support = function(hid: HidHandle): string?
        local version = firmware(hid)
        return if version == "0.5" then version else nil
    end,
    read = read,
    encode = encode,
    write = write,
}
