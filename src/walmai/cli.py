"""``walmai`` — the WalmAI command line.

Bare ``walmai`` starts the first-run name setup (the WalmAI flow) and then an
interactive chat. Other commands: setup, name, chat, voice, serve, start, stop,
status, restart, gui, doctor, say, listen, version.
"""

from __future__ import annotations

import os
import sys
import time


def _console():
    from rich.console import Console

    return Console()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _ensure_name(console) -> str:
    """The WalmAI flow: ask for the AI name on first run."""
    from walmai import branding

    if not branding.is_setup():
        from walmai import namesetup

        if sys.stdin.isatty():
            return namesetup.run_setup_cli(console)
        env = namesetup.setup_from_env()
        if env:
            return env
        return branding.set_name("WalmAI")
    return branding.get_name()


def _resolve_engine(console):
    """Return ``(engine_name, engine, model)`` or exit with a helpful message."""
    from openjarvis.core.config import load_config as oj_load_config
    from openjarvis.engine import get_engine
    from openjarvis.intelligence import register_builtin_models

    register_builtin_models()
    oj_config = oj_load_config()
    resolved = get_engine(oj_config)
    if resolved is None:
        console.print(
            "[red bold]Koi inference engine available nahi![/red bold]\n"
            "  llama.cpp / Ollama / vLLM chalayein, ya cloud keys set karein."
        )
        sys.exit(1)
    engine_name, engine = resolved
    model = getattr(getattr(oj_config, "intelligence", None), "default_model", "") or ""
    try:
        available = engine.list_models() or []
        if available and model not in available:
            model = available[0]
    except Exception:
        pass
    model = model or engine_name
    return engine_name, engine, model, oj_config


# ---------------------------------------------------------------------------
# Chat / voice
# ---------------------------------------------------------------------------


def chat_loop(console, engine, model, oj_config, *, voice_mode: bool = False) -> None:
    from walmai import branding, voice as voice_mod

    name = branding.get_name()
    console.print(
        f"[bold red]{name}[/bold red] — {branding.ui_strings()['greeting_en']}\n"
        "[dim]/quit exit · /name <naam> rename · /help[/dim]\n"
    )
    history: list[dict] = []
    system = {"role": "system", "content": branding.persona_system_prompt()}

    while True:
        try:
            if voice_mode:
                console.print("[green]Bolien... (mic sun raha hai)[/green]")
                audio, sr = voice_mod.record_until_silence()
                user_text = voice_mod.transcribe(audio, sr)
                if not user_text:
                    continue
                console.print(f"[bold]Aap:[/bold] {user_text}")
            else:
                user_text = console.input("[bold cyan>Aap >[/bold cyan] ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print()
            break
        if not user_text:
            continue
        low = user_text.lower()
        if low in ("/quit", "/exit"):
            break
        if low == "/help":
            console.print("/quit · /exit · /name <naam> · /history · /clear")
            continue
        if low.startswith("/name"):
            parts = user_text.split(maxsplit=1)
            if len(parts) > 1:
                from walmai import namesetup

                namesetup.rename_cli(parts[1], console)
            else:
                console.print(f"Current naam: [bold]{name}[/bold]")
            continue
        if low == "/clear":
            history.clear()
            console.print("[dim]History clear.[/dim]")
            continue
        if low == "/history":
            for m in history:
                console.print(f"[dim]{m['role']}: {m['content'][:120]}[/dim]")
            continue

        messages = [system, *history, {"role": "user", "content": user_text}]
        t0 = time.time()
        try:
            from openjarvis.core.types import Message, Role

            oj_messages = [
                Message(role=Role(str(m["role"])), content=m["content"])
                for m in messages
            ]
            reply = engine.generate(oj_messages, model=model)
            if isinstance(reply, dict):
                content = reply.get("content") or str(reply)
            else:
                content = getattr(reply, "content", str(reply))
        except Exception as exc:
            console.print(f"[red]Engine error: {exc}[/red]")
            continue
        dt = time.time() - t0
        history.append({"role": "user", "content": user_text})
        history.append({"role": "assistant", "content": content})
        if len(history) > 40:
            del history[:-40]
        console.print(f"[bold red]{name} >[/bold red] {content} [dim]({dt:.1f}s)[/dim]")
        if voice_mode:
            try:
                voice_mod.speak(content)
            except Exception:
                pass


def _voice_chat(console) -> None:
    from walmai import branding, voice as voice_mod

    _ensure_name(console)
    console.print(f"[bold]{branding.get_name()} voice mode[/bold] — Enter dabayein aur bolein.")
    if not voice_mod.wake_word_available():
        console.print("[dim]Tip: pip install walmai[wakeword] se wake-word mode mil sakta hai.[/dim]")
    engine_name, engine, model, oj_config = _resolve_engine(console)
    console.print(f"[dim]Engine: {engine_name} · Model: {model}[/dim]")
    try:
        chat_loop(console, engine, model, oj_config, voice_mode=True)
    except KeyboardInterrupt:
        pass


def _text_chat(console) -> None:
    from walmai import branding

    _ensure_name(console)
    engine_name, engine, model, oj_config = _resolve_engine(console)
    console.print(f"[dim]Engine: {engine_name} · Model: {model} · AI: {branding.get_name()}[/dim]")
    chat_loop(console, engine, model, oj_config)


# ---------------------------------------------------------------------------
# Server lifecycle
# ---------------------------------------------------------------------------


def _server_state() -> dict | None:
    from walmai.serve_cmd import read_state

    return read_state()


def _pid_alive(pid: int) -> bool:
    try:
        import psutil

        return psutil.pid_exists(pid)
    except ImportError:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False


def _start_daemon(console, port: int | None = None) -> int:
    state = _server_state()
    if state and _pid_alive(state.get("pid", -1)):
        console.print(f"[yellow]WalmAI server pehle se chal raha hai (PID {state['pid']}).[/yellow]")
        return state["port"]
    from walmai.config import load_config

    cfg = load_config()
    bind_port = port if port is not None else cfg.server.port
    import subprocess

    proc = subprocess.Popen(
        [sys.executable, "-m", "walmai", "serve", "--port", str(bind_port)],
        cwd=str(__import__("pathlib").Path(__file__).resolve().parents[2]),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=0x08000000 if os.name == "nt" else 0,
    )
    for _ in range(60):
        time.sleep(1)
        state = _server_state()
        if state and _pid_alive(state.get("pid", -1)):
            console.print(
                f"[green]✓ WalmAI server chal raha hai[/green] — "
                f"http://{state['host']}:{state['port']} (PID {state['pid']}, AI: {state.get('ai_name')})"
            )
            return state["port"]
    console.print("[red]Server start nahi hua — logs: ~/.walmai/desktop-services.log[/red]")
    sys.exit(1)


def _stop_daemon(console) -> None:
    state = _server_state()
    if not state or not _pid_alive(state.get("pid", -1)):
        console.print("[yellow]WalmAI server already band hai.[/yellow]")
        return
    import subprocess

    try:
        subprocess.run(["taskkill", "/PID", str(state["pid"]), "/T", "/F"],
                       check=False, creationflags=0x08000000 if os.name == "nt" else 0)
    except Exception:
        pass
    console.print("[green]✓ WalmAI server band kar diya.[/green]")


# ---------------------------------------------------------------------------
# CLI definition
# ---------------------------------------------------------------------------

try:
    import click
except ImportError:  # pragma: no cover
    click = None  # type: ignore


def build_cli():
    import click

    @click.group(invoke_without_command=True)
    @click.pass_context
    def cli(ctx):
        """WalmAI — aapka personal AI, aapke device par, aapke naam se."""
        if ctx.invoked_subcommand is None:
            _text_chat(_console())

    @cli.command()
    def setup():
        """AI ka naam set karein (first-run WalmAI flow)."""
        from walmai import namesetup

        namesetup.run_setup_cli(_console(), force=True)

    @cli.command(context_settings=dict(ignore_unknown_options=True))
    @click.argument("new_name", required=False)
    def name(new_name):
        """AI ka naam badlein: walmai name "Jarivs"."""
        from walmai import namesetup

        console = _console()
        if new_name:
            namesetup.rename_cli(new_name, console)
        else:
            namesetup.run_setup_cli(console, force=True)

    @cli.command()
    def chat():
        """Interactive text chat."""
        _text_chat(_console())

    @cli.command()
    def voice():
        """Voice chat: bolein, jawab sunen."""
        _voice_chat(_console())

    @cli.command("voice-backend")
    @click.argument("tts", required=False)
    @click.option("--stt", "stt_backend", default=None)
    def voice_backend(tts, stt_backend):
        """Voice engine backend set karein: walmai voice-backend voicestudio|edge|auto --stt faster-whisper|voicestudio."""
        from walmai.config import load_config, save_config

        cfg = load_config()
        if tts:
            b = tts.strip().lower()
            if b not in ("edge", "voicestudio", "auto"):
                raise click.BadParameter("TTS backend: edge | voicestudio | auto")
            cfg.voice.tts_backend = b
        if stt_backend:
            s = stt_backend.strip().lower()
            if s not in ("faster-whisper", "voicestudio"):
                raise click.BadParameter("STT backend: faster-whisper | voicestudio")
            cfg.voice.stt_backend = s
        save_config(cfg)
        console = _console()
        console.print(f"TTS backend: [cyan]{cfg.voice.tts_backend}[/cyan] · STT backend: [cyan]{cfg.voice.stt_backend}[/cyan]")
        if cfg.voice.tts_backend in ("voicestudio", "auto") or cfg.voice.stt_backend == "voicestudio":
            from walmai import voice as voice_mod

            vs = voice_mod.voicestudio_status()
            if vs.get("reachable"):
                console.print(
                    f"[green]✓ VoiceStudio reachable[/green] ({vs['url']}) — "
                    f"TTS: {vs.get('tts_active')}, ASR: {vs.get('asr_active')}"
                )
            else:
                console.print("[yellow]VoiceStudio reachable nahi — built-in engines fallback use honge[/yellow]")

    @cli.command()
    @click.option("--port", default=None, type=int)
    def serve(port):
        """API server foreground mein chalayein."""
        from walmai.serve_cmd import serve as _serve

        _serve(port=port)

    @cli.command()
    @click.option("--port", default=None, type=int)
    def start(port):
        """Server background daemon ke tor par chalayein."""
        _start_daemon(_console(), port)

    @cli.command()
    def stop():
        """Server band karein."""
        _stop_daemon(_console())

    @cli.command()
    def status():
        """Server status dikhayein."""
        console = _console()
        state = _server_state()
        if state and _pid_alive(state.get("pid", -1)):
            from walmai import branding

            console.print(
                f"[green]✓ {branding.get_name()} server chal raha hai[/green] "
                f"(PID {state['pid']}) — http://{state['host']}:{state['port']}"
            )
        else:
            console.print("[yellow]WalmAI server band hai. Shuru karne ke liye: walmai start[/yellow]")

    @cli.command()
    def restart():
        """Server restart karein."""
        _stop_daemon(_console())
        time.sleep(1)
        _start_daemon(_console())

    @cli.command()
    @click.option("--no-browser", is_flag=True)
    def gui(no_browser):
        """Desktop shell + HUD browser mein kholein."""
        from walmai import desktop

        if no_browser:
            desktop.main(["--no-open"])
        else:
            desktop.main(["--open"])

    @cli.command()
    def doctor():
        """Health checks: naam, engine, voice, frontend, server."""
        console = _console()
        rows = []
        # name
        from walmai import branding

        rows.append(("AI naam", branding.get_name() if branding.is_setup() else "[yellow]setup pending — walmai setup[/yellow]"))
        # python/node
        rows.append(("Python", sys.version.split()[0]))
        import shutil
        import subprocess

        node = shutil.which("node")
        rows.append(("Node.js", subprocess.run([node or "node", "--version"], capture_output=True, text=True).stdout.strip() if node else "[red]missing[/red]"))
        # engine
        try:
            engine_name, _engine, model, _cfg = _resolve_engine(console)
            rows.append(("Engine", f"[green]{engine_name}[/green] · model: {model}"))
        except SystemExit:
            rows.append(("Engine", "[red]koi engine available nahi[/red]"))
        # voice
        from walmai import voice as voice_mod

        rows.append(("Wake word", "[green]openwakeword installed[/green]" if voice_mod.wake_word_available() else "[dim]optional extra: walmai[wakeword][/dim]"))
        try:
            import edge_tts  # noqa: F401

            rows.append(("TTS (edge)", "[green]edge-tts available[/green]" if True else ""))
        except ImportError:
            rows.append(("TTS (edge)", "[yellow]edge-tts missing[/yellow]"))
        rows.append(("TTS backend", voice_mod.tts_backend_name()))
        rows.append(("STT backend", voice_mod.stt_backend_name()))
        from walmai import ultron_mount

        report = ultron_mount.mount_report()
        if report["mounted"]:
            rows.append(("OpenUltron routes", f"[green]{len(report['mounted'])} group(s) mounted[/green] (managed-agents, approvals, connectors, research, …)"))
        else:
            src = ultron_mount.find_ultron_src()
            rows.append(("OpenUltron routes", "[dim]not mounted — OpenUltron checkout nahi mila (WALMAI_ULTRON_SRC set karein)[/dim]" if src is None else "[yellow]found but nothing mounted — see doctor log[/yellow]"))
        if voice_mod.tts_backend_name() in ("voicestudio", "auto") or voice_mod.stt_backend_name() == "voicestudio":
            vs = voice_mod.voicestudio_status()
            if vs.get("reachable"):
                rows.append(("VoiceStudio", f"[green]reachable[/green] {vs['url']} — TTS: {vs.get('tts_active')}, ASR: {vs.get('asr_active')}"))
            else:
                rows.append(("VoiceStudio", f"[yellow]not reachable[/yellow] ({vs.get('url')}) — built-in engines use ho rahe hain"))
        # frontend
        from walmai import services

        rows.append(("HUD frontend", "[green]node_modules ready[/green]" if services.frontend_dependencies_installed() else "[yellow]npm install needed (frontend/)[/yellow]"))
        # server
        state = _server_state()
        if state and _pid_alive(state.get("pid", -1)):
            rows.append(("Server", f"[green]running[/green] PID {state['pid']} — http://{state['host']}:{state['port']}"))
        else:
            rows.append(("Server", "[dim]band (walmai start)[/dim]"))

        from rich.table import Table

        table = Table(title=f"{branding.get_name()} Doctor")
        table.add_column("Check")
        table.add_column("Result")
        for k, v in rows:
            table.add_row(k, str(v))
        console.print(table)

    @cli.command()
    @click.argument("text", required=False)
    def say(text):
        """TTS test: walmai say "hello"."""
        from walmai import branding, voice as voice_mod

        text = text or branding.ui_strings()["tts_intro"]
        audio, sr = voice_mod.synth(branding.tts_line(text))
        voice_mod._play(audio, sr)

    @cli.command()
    def listen():
        """STT test: mic se ek line record + transcribe."""
        from walmai import voice as voice_mod

        console = _console()
        console.print("[green]Boliye...[/green]")
        audio, sr = voice_mod.record_until_silence()
        text = voice_mod.transcribe(audio, sr)
        console.print(f"[bold]Aap ne kaha:[/bold] {text or '(kuch sunai nahi diya)'}")

    @cli.command()
    @click.argument("state", required=False)
    def lan(state):
        """Phone app ke liye server ko LAN par expose karein: walmai lan on|off."""
        import socket

        from walmai.config import load_config, save_config

        cfg = load_config()
        want_on = (state or "toggle").lower()
        if want_on in ("on", "1", "true"):
            host = "0.0.0.0"
        elif want_on in ("off", "0", "false"):
            host = "127.0.0.1"
        else:
            host = "127.0.0.1" if cfg.server.host == "0.0.0.0" else "0.0.0.0"
        cfg.server.host = host
        save_config(cfg)
        click.echo(f"Server host: {host}")
        if host == "0.0.0.0":
            # Best-effort LAN IP discovery
            ip = "unknown"
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.connect(("8.8.8.8", 80))
                ip = s.getsockname()[0]
                s.close()
            except OSError:
                pass
            click.echo(
                f"Phone ab is address se connect karega: http://{ip}:{cfg.server.port}\n"
                "(Windows Firewall par Python ke liye inbound allow karein, phir "
                "'walmai restart' se server LAN par bind hoga)"
            )
        else:
            click.echo("Server sirf is machine par reachable hai (127.0.0.1).")

    @cli.command()
    def version():
        """Version dikhayein."""
        from walmai import __version__

        click.echo(f"walmai {__version__}")

    return cli


def main() -> None:
    if sys.platform == "win32":
        for _stream in (sys.stdout, sys.stderr):
            if hasattr(_stream, "reconfigure"):
                try:
                    _stream.reconfigure(encoding="utf-8", errors="replace")
                except (AttributeError, OSError):
                    pass
    cli = build_cli()
    cli()


if __name__ == "__main__":
    main()
