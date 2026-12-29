"""Local Kokoro inference with phoneme timings from the model's duration predictor."""

import contextlib, ctypes, io, json, os, re, sys, wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from packs import MODEL, destination, voice_key, check_bytes

RATE = 24000
VOCAB = json.loads((ROOT / "tokenizer.json").read_text("utf-8"))["model"]["vocab"]
PUNCT = ",.!?;:…—"
TENSOR = "/encoder/Gather_output_0"


def varint(n):
    return bytes([n]) if n < 128 else bytes([128 | (n & 127)]) + varint(n >> 7)


def field(number, value):
    # Only length-delimited protobuf fields are needed for the extra nodes.
    return varint(number * 8 + 2) + varint(len(value)) + value


def expression_graph(raw):
    """Expand the model's own voiced pitch contour before waveform synthesis.

    This adapter is specific to the verified, opset 20 graph in assets.json.
    Keep its file intact and avoid shipping a second model or a protobuf SDK.
    """
    pitch = b"/encoder/F0_proj/Conv_output_0"
    original = b"_" + pitch[1:]
    producer = field(2, pitch)
    graph_size = 92360917
    header = b"\x3a" + varint(graph_size)
    if raw[24:29] != header or raw.count(producer) != 1:
        raise ValueError("Unexpected voice model layout.")
    # Rename just the output of the pitch predictor. The decoder continues
    # to read its usual tensor, now supplied by the final Where operation.
    raw = raw.replace(producer, field(2, original), 1)

    def node(op, out, *inputs):
        return field(
            1, b"".join(field(1, v) for v in inputs) + field(2, out) + field(4, op)
        )

    # Tensor type float[1], matching the existing "speed" input.
    scalar = b"\x12\x0a\x0a\x08\x08\x01\x12\x04\x0a\x02\x08\x01"
    extra = b"".join(
        field(11, field(1, name) + scalar)
        for name in (
            b"threshold",
            b"zero",
            b"one",
            b"spread",
            b"lift",
            b"cap",
            b"damping",
        )
    )
    extra += b"".join(
        (
            node(b"Greater", b"voiced", original, b"threshold"),
            node(b"Where", b"hz", b"voiced", original, b"zero"),
            node(b"Where", b"mask", b"voiced", b"one", b"zero"),
            node(b"ReduceSum", b"totalHz", b"hz"),
            node(b"ReduceSum", b"frames", b"mask"),
            node(b"Max", b"safeFrames", b"frames", b"one"),
            node(b"Div", b"centerHz", b"totalHz", b"safeFrames"),
            node(b"Sub", b"deviation", original, b"centerHz"),
            # Adapt to this narrator on this phrase. A broad natural pitch
            # range needs less expansion than a relatively level reading.
            node(b"Max", b"safeCenter", b"centerHz", b"one"),
            node(b"Div", b"relative", b"deviation", b"safeCenter"),
            node(b"Mul", b"voicedDev", b"relative", b"mask"),
            node(b"Mul", b"squaredDev", b"voicedDev", b"voicedDev"),
            node(b"ReduceSum", b"sumSquares", b"squaredDev"),
            node(b"Div", b"variation", b"sumSquares", b"safeFrames"),
            node(b"Mul", b"attenuation", b"variation", b"damping"),
            node(b"Add", b"divisor", b"one", b"attenuation"),
            node(b"Mul", b"inflection", b"relative", b"spread"),
            node(b"Add", b"requested", b"inflection", b"lift"),
            node(b"Div", b"adaptive", b"requested", b"divisor"),
            # Round off large changes instead of flattening the pitch at
            # a hard ceiling. Fade changes away near unvoiced consonants.
            node(b"Div", b"normalized", b"adaptive", b"cap"),
            node(b"Tanh", b"softLimit", b"normalized"),
            node(b"Mul", b"limitHz", b"hz", b"cap"),
            node(b"Sub", b"room", b"hz", b"threshold"),
            node(b"Max", b"headroom", b"room", b"zero"),
            node(b"Min", b"allowed", b"headroom", b"limitHz"),
            node(b"Mul", b"boundedHz", b"allowed", b"softLimit"),
            node(b"Add", b"adjusted", original, b"boundedHz"),
            node(b"Where", pitch, b"voiced", b"adjusted", original),
        )
    )
    # Append fields to ModelProto.graph, before the opset declarations.
    # The duration predictor divides its per-token durations by "speed".
    # Let it accept one factor per phoneme, keeping the model's timing output
    # authoritative for playback, highlighting and replay.
    old = field(11, field(1, b"speed") + scalar)
    dynamic = field(
        11,
        field(1, b"speed") + field(2, field(1, b"\x08\x01" + field(2, field(1, b"")))),
    )
    if raw.count(old) != 1:
        raise ValueError("Unexpected speech rate input.")
    raw = raw.replace(old, dynamic, 1)
    graph_size += len(dynamic) - len(old)
    end = 29 + graph_size
    return b"".join(
        (
            raw[:25],
            varint(graph_size + len(extra)),
            memoryview(raw)[29:end],
            extra,
            raw[end:],
        )
    )


def delivery(words, expression, voice=None):
    amount = max(0, min(100, expression)) / 100
    bella = voice == "af_bella"
    end = words[-1].rstrip("”’\"')]}")
    # The voice's natural contour supplies the emphasis. Adjust the overall
    # register and cadence only slightly for different kinds of sentences.
    lift, pace = (0.0, 0.0)
    if end.endswith("!"):
        lift, pace = 0.075, 0.065
    elif end.endswith("?"):
        lift, pace = 0.05, -0.04
    elif end.endswith(("…", "...")):
        lift, pace = -0.04, -0.085
    elif end.endswith((",", ";", ":", "—")):
        pace = 0.025
    elif len(words) <= 5:
        pace = -0.035
    return dict(
        speed=1 + amount * pace * (1 if bella else 0.55),
        threshold=55,
        zero=0,
        one=1,
        # Keep Bella's familiar midrange and open up the upper end.
        spread=(1.10 + 0.52 * amount**2 if bella else 0.78) * amount,
        lift=lift * amount * (1.12 if bella else 0.45),
        cap=0.34 if bella else 0.115,
        damping=2.5 if bella else 11.0,
    )


def phrasing(np, symbols, positions, endings, expression, pace):
    """Slow prominent words, ease through unstressed syllables and let punctuation breathe."""
    strength = max(0, min(expression, 100)) / 100
    rate = np.full(len(symbols) + 2, pace, dtype=np.float32)
    emphasis = []
    for i, (a, b) in enumerate(zip(positions, endings)):
        tail = positions[i + 1] if i + 1 < len(positions) else len(symbols) + 2
        sounds = symbols[a - 1 : b - 1]
        pause = symbols[b - 1 : tail - 1].strip()
        # eSpeak marks lexical stress while phonemizing each clause.
        weight = 0.7 if "ˈ" in sounds else -0.65
        if len(sounds) >= 7:
            weight += 0.25
        if pause or i == len(positions) - 1:
            weight = max(weight, 0.85)
        if pause.startswith(("!", "?")):
            weight = 1.2
        emphasis.append(weight * strength)
        rate[a:b] *= 1 + strength * (0.035 - 0.145 * weight)
        if pause:
            rate[b : tail - 1] *= 1 - 0.24 * strength
    return rate, emphasis


def shape_energy(np, y, edges, positions, endings, emphasis):
    # A smooth gain envelope emphasizes stressed words without clipping
    # peaks or changing the duration of the generated passage.
    centers = [(edges[a] + edges[b]) * 0.5 for a, b in zip(positions, endings)]
    gains = np.exp(np.array(emphasis) * 0.26)
    curve = np.interp(np.arange(len(y)), centers, gains)
    y = y * curve
    return y / max(1.0, np.max(np.abs(y)) / 0.98)


def graph():
    raw = check_bytes(MODEL, destination(MODEL).read_bytes())
    # In this hash-pinned ONNX graph the per-phoneme INT64 duration vector
    # is already a ValueInfoProto. Expose it as an additional graph output
    # (field 12 instead of 13). The original file and weights stay unchanged.
    marker = b"\x6a\x2e\x0a\x18" + TENSOR.encode() + b"\x12\x12\x0a\x10\x08\x07"
    if raw.count(marker) != 1:
        raise ValueError("This speech model doesn't expose word timing.")
    return expression_graph(raw.replace(marker, b"\x62" + marker[1:], 1))


class English:
    def __init__(self):
        import espeakng_loader as es

        self.lib = dll = ctypes.CDLL(es.get_library_path())
        dll.espeak_Initialize.argtypes = [
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int,
        ]
        dll.espeak_SetVoiceByName.argtypes = [ctypes.c_char_p]
        dll.espeak_TextToPhonemes.argtypes = [
            ctypes.POINTER(ctypes.c_char_p),
            ctypes.c_int,
            ctypes.c_int,
        ]
        dll.espeak_TextToPhonemes.restype = ctypes.c_char_p
        folder = str(Path(es.get_data_path()).parent).encode()
        if dll.espeak_Initialize(2, 0, folder, 0x8000) < 0:
            raise RuntimeError("The English pronunciation files could not be loaded.")

    def phonemes(self, text, british):
        p = ctypes.c_char_p(text.encode("utf8"))
        parts = []
        for _ in range(40):
            if not p.value:
                break
            raw = self.lib.espeak_TextToPhonemes(ctypes.byref(p), 1, 2)
            if raw:
                parts.append(raw.decode("utf8"))
        ipa = " ".join(parts)
        # Convert eSpeak IPA to the compact Kokoro English vocabulary.
        ipa = re.sub(r"\([a-z]{2}(?:-[a-z]+)?\)", "", ipa)
        for old, new in (
            ("dʒ", "ʤ"),
            ("tʃ", "ʧ"),
            ("aɪ", "I"),
            ("aʊ", "W"),
            ("eɪ", "A"),
            ("ɔɪ", "Y"),
            ("oʊ", "O"),
            ("əʊ", "Q"),
            ("ɚ", "əɹ"),
            ("ɐ", "ə"),
            ("ɾ", "T"),
            ("ʔ", "t"),
        ):
            ipa = ipa.replace(old, new)
        if not british:
            ipa = ipa.replace("ɜːɹ", "ɜɹ").replace("ɜː", "ɜɹ").replace("ː", "")
        return "".join(x for x in ipa if x in VOCAB).strip()

    def tokens(self, words, voice):
        uk = voice.startswith("b")
        if self.lib.espeak_SetVoiceByName(b"en" if uk else b"en-us") != 0:
            raise RuntimeError("The English pronunciation dictionary is missing.")
        # Ask for whole clauses to keep stress and contextual pronunciations.
        # Expanded numbers or contractions can change the word count. In that
        # case use the printed word boundaries for that clause.
        group = []
        output = []
        for i, word in enumerate(words):
            s = word.strip('“”"()[]{}‘’')
            clean = s.rstrip(PUNCT)
            group.append(clean or s)
            if clean != s or i + 1 == len(words):
                ps = self.phonemes(" ".join(group), uk).split()
                if len(ps) != len(group):
                    ps = [self.phonemes(x, uk) or " " for x in group]
                if clean != s:
                    ps[-1] += s[-1]
                output.extend(ps)
                group = []
        return output


class Synth:
    def __init__(self):
        import numpy as np
        import onnxruntime as ort

        self.np = np
        self.device = "cpu"
        self.g2p = English()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = min(4, max(1, (os.cpu_count() or 4) // 2))
        opts.inter_op_num_threads = 1
        opts.enable_cpu_mem_arena = False
        self.model = ort.InferenceSession(
            graph(), opts, providers=["CPUExecutionProvider"]
        )
        self.cached = None

    def render(self, words, voice, expression=0):
        np = self.np
        if self.cached != voice:
            k = voice_key(voice)
            data = check_bytes(k, destination(k).read_bytes())
            self.styles = np.frombuffer(data, dtype="<f4").reshape(-1, 256)
            self.cached = voice
        groups = self.g2p.tokens(words, voice)
        samples = []
        starts = []
        stops = []
        offset = 0
        while groups:
            symbols = ""
            positions = []
            endings = []
            while groups:
                piece = groups[0][:500]
                if symbols and len(symbols) + 1 + len(piece) > 508:
                    break
                if positions:
                    symbols += " "
                positions.append(len(symbols) + 1)
                endings.append(positions[-1] + max(1, len(piece.rstrip(PUNCT))))
                symbols += piece
                groups.pop(0)
            ids = [0] + [VOCAB[ch] for ch in symbols] + [0]
            params = delivery(words, expression, voice)
            rates, emphasis = phrasing(
                np,
                symbols,
                positions,
                endings,
                expression * (0.95 if voice == "af_bella" else 0.55),
                params.pop("speed"),
            )
            y, d = self.model.run(
                ["waveform", TENSOR],
                {
                    "input_ids": np.array([ids], dtype=np.int64),
                    "speed": rates,
                    "style": self.styles[len(symbols) - 1 : len(symbols)],
                    **{
                        name: np.array([value], dtype=np.float32)
                        for name, value in params.items()
                    },
                },
            )
            y = y.reshape(-1)
            d = d.reshape(-1)
            if len(d) != len(ids) or d.sum() <= 0 or not len(y):
                raise ValueError("No speech timings for this passage.")
            edges = np.concatenate(([0], np.cumsum(d))) * (len(y) / d.sum())
            if expression:
                y = shape_energy(np, y, edges, positions, endings, emphasis)
            stops.extend(round(1000 * (offset + edges[i]) / RATE) for i in endings)
            starts.extend(round(1000 * (offset + edges[i]) / RATE) for i in positions)
            samples.append((y.clip(-1, 1) * 32767).astype("<i2").tobytes())
            offset += len(y)
        if len(starts) != len(words):
            raise ValueError("The spoken words could not be aligned.")
        out = io.BytesIO()
        with wave.open(out, "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(RATE)
            f.writeframes(b"".join(samples))
        return out.getvalue(), starts, stops


if __name__ == "__main__":
    import struct, traceback

    sink = sys.stdout.buffer

    def send(data, clip=b""):
        hdr = json.dumps(data).encode()
        sink.write(struct.pack("<II", len(hdr), len(clip)) + hdr + clip)
        sink.flush()

    with contextlib.redirect_stdout(sys.stderr):
        try:
            engine = Synth()

            send({"ready": engine.device})
            for line in sys.stdin.buffer:
                try:
                    voice, words, *settings = json.loads(line)
                    clip, ms, stops = engine.render(words, voice, *settings)
                    send({"ms": ms, "stops": stops, "fallback": 0}, clip)
                except Exception as e:
                    traceback.print_exc()
                    send({"error": str(e) or repr(e)})
        except Exception as e:
            traceback.print_exc()
            send({"error": str(e) or repr(e)})
