"""Commands for GoXLRGB, for example: rgb play fire --color blue

Run them with rgb.cmd on Windows, and goxlrgb on Linux."""
import argparse
import subprocess
import sys
import time

from . import CODE, DATA, ROOT, WINDOWS, service
from .effects import COLORABLE, COLORS
from .settings import MUTES, PLAYABLE

if WINDOWS:
    from . import startup
else:
    from . import startup_linux as startup

WHEN = "with Windows" if WINDOWS else "when you log in"
ORIGINAL_IN_THE_WAY = 3  # exit code; the window looks for it


def start_service():
    """Start the service on its own, so it outlives this window."""
    command = [startup.background_python(), "-m", "goxlrgb", "service"]
    quiet = {name: subprocess.DEVNULL for name in ("stdin", "stdout", "stderr")}
    if WINDOWS:
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        try:
            subprocess.Popen(command, cwd=ROOT, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB,
                             **quiet)
        except OSError:  # some terminals don't allow breaking away
            subprocess.Popen(command, cwd=ROOT, creationflags=flags, **quiet)
    else:
        subprocess.Popen(command, cwd=ROOT, start_new_session=True, **quiet)
    for _ in range(100):
        time.sleep(0.1)
        if connection := service.connect():
            return connection
    raise ValueError(f"The service didn't start. Its log is {DATA / 'service.log'}")


def describe(reply):
    color = f", {reply['color']}" if reply["color"] else ""
    rate = f", {reply['fps']:g} updates a second" if reply["fps"] else ""
    print(reply["state"][0].upper() + reply["state"][1:])
    print(f"Effect: {reply['title']}{color}, speed {reply['speed']:g}, "
          f"brightness {reply['brightness']:g}%, mutes {reply['mutes']}{rate}")


def build_parser():
    parser = argparse.ArgumentParser(prog="rgb" if WINDOWS else "goxlrgb", description="Live light effects for the GoXLR")
    commands = parser.add_subparsers(dest="command", required=True)
    play = commands.add_parser("play", help="play an effect, or the last one")
    play.add_argument("effect", nargs="?", help=f"{', '.join(PLAYABLE)}, or the name of one you made")
    adjust = commands.add_parser("set", help="change how it looks, without starting or stopping it")
    for part in (play, adjust):
        part.add_argument("--color", help=f"{', '.join(COLORS)}, a code like FF8800, or default "
                                          f"(for {', '.join(COLORABLE)})")
        part.add_argument("--speed", type=float, help="1 is normal, 0.5 is half")
        part.add_argument("--brightness", type=float, help="5 to 100")
        part.add_argument("--updates", type=float, help="updates a second, 5 to 30; fewer is lighter but less smooth")
        part.add_argument("--firmware", metavar="VERSION", help="try GoXLRGB on this untested firmware version")
        part.add_argument("--mutes", choices=MUTES, help="muted and selected buttons. join: they stand out; "
                          "normal: they look like your profile; cover: no difference")
        part.add_argument("--lit-color", metavar="COLOR", help="the color they stand out in for this effect, or default; black darkens them")
        part.add_argument("--lit-strength", type=float, metavar="PERCENT", help="how much they stand out for this effect, 5 to 100")
    commands.add_parser("stop", help="go back to your profile's lighting")
    commands.add_parser("status", help="show what's happening")
    commands.add_parser("quit", help="close the background service")
    commands.add_parser("restart", help="restart the background service, for example after an update")
    commands.add_parser("service", help="run the service here (normally started for you)")
    switch = commands.add_parser("startup", help="start with Windows" if WINDOWS else "start when you log in")
    if not WINDOWS:
        commands.add_parser("app", help="open the app in your browser")
    switch.add_argument("switch", choices=("on", "off", "status"))
    switch.add_argument("--replace", action="store_true", help="remove the original utility from startup")
    return parser


def open_app():
    """Open the page in the browser. An update may have left an older service running."""
    connection = service.connect()
    if connection and service.ask(connection, "look").get("code") != CODE:
        stop_service(connection)
        connection = None
    with connection or start_service() as connection:
        reply = service.ask(connection, "page")
    if "error" in reply:
        raise ValueError(reply["error"])
    startup.open_address(reply["address"])
    return 0


def stop_service(connection):
    with connection:
        service.ask(connection, "quit")
    for _ in range(100):
        time.sleep(0.1)
        if not (old := service.connect()):
            break
        old.close()


def run(parser, args):
    if args.command == "service":
        return service.main()
    if args.command == "app":
        return open_app()
    if args.command == "startup":
        if args.switch == "on":
            if not startup.turn_on(replace=args.replace):
                print(f"The original GoXLR Utility starts {WHEN}, and only one can run at a time.\n"
                      f"To remove it from startup and use the custom one: {parser.prog} startup on --replace")
                return ORIGINAL_IN_THE_WAY
        elif args.switch == "off":
            startup.turn_off()
        print(f"GoXLRGB and the custom utility start {WHEN}." if startup.is_on()
              else f"GoXLRGB doesn't start {WHEN}.")
        if args.switch == "status" and startup.is_on() and startup.originals():
            print("But the original GoXLR Utility does too, and only one can run at a time.")
            return ORIGINAL_IN_THE_WAY
        return 0

    change = {k: v for k in ("effect", "color", "speed", "brightness", "updates", "mutes", "firmware", "lit_color", "lit_strength")
              if (v := getattr(args, k, None)) is not None}
    if args.command == "set" and not change:
        parser.error("say what to change, for example --speed 0.5")
    connection = service.connect()
    if args.command == "restart":
        if connection:
            stop_service(connection)
        start_service().close()
        print("Restarted. If an effect was playing, it carries on.")
        return 0
    if not connection:
        if args.command not in ("play", "set"):
            print("The service isn't running.")
            return 0
        connection = start_service()

    with connection:
        if args.command == "quit":
            service.ask(connection, "quit")
            print("The service is closing.")
            return 0
        if args.command == "status":
            reply = service.ask(connection, "status")
        else:
            if args.command != "set":
                change["playing"] = args.command == "play"
            reply = service.ask(connection, "set", change=change)
        if args.command in ("play", "stop"):  # give it a moment, so the answer says how it went
            for _ in range(30):
                settled = ("playing", "waiting", "paused") if args.command == "play" else ("stopped", "paused")
                if "error" in reply or reply["state"].startswith(settled):
                    break
                time.sleep(0.1)
                reply = service.ask(connection, "status")
    if "error" in reply:
        raise ValueError(reply["error"])
    describe(reply)
    return 0


def main(arguments=None):
    parser = build_parser()
    args = parser.parse_args(arguments)
    try:
        return run(parser, args)
    except (ValueError, OSError, EOFError, subprocess.CalledProcessError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
