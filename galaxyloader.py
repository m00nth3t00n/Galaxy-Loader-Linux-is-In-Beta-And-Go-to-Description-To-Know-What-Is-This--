import os
import sys
import json
import zipfile
import threading
import platform
import subprocess
import time
import ctypes
from ctypes import wintypes
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

CURRENT_OS = platform.system()
CONFIG_FILE = "galaxyloader_config.json"

if CURRENT_OS == "Linux":
    print("Linux support is currently in beta and disabled.")
    sys.exit(0)

def inject_dll_windows(pid, dll_path):
    PROCESS_ALL_ACCESS = 0x1F0FFF
    MEM_COMMIT = 0x1000
    MEM_RESERVE = 0x2000
    PAGE_READWRITE = 0x04

    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    dll_bytes = os.path.abspath(dll_path).encode('utf-8') + b'\x00'

    h_process = kernel32.OpenProcess(PROCESS_ALL_ACCESS, False, pid)
    if not h_process:
        return False

    arg_address = kernel32.VirtualAllocEx(
        h_process, 0, len(dll_bytes), MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE
    )
    if not arg_address:
        kernel32.CloseHandle(h_process)
        return False

    written = ctypes.c_size_t(0)
    kernel32.WriteProcessMemory(
        h_process, arg_address, dll_bytes, len(dll_bytes), ctypes.byref(written)
    )

    h_kernel32 = kernel32.GetModuleHandleA(b"kernel32.dll")
    h_loadlib = kernel32.GetProcAddress(h_kernel32, b"LoadLibraryA")

    thread_id = wintypes.DWORD(0)
    h_thread = kernel32.CreateRemoteThread(
        h_process, None, 0, h_loadlib, arg_address, 0, ctypes.byref(thread_id)
    )

    kernel32.CloseHandle(h_process)
    return bool(h_thread)

def find_fortnite_exe(root_folder):
    standard = os.path.join(
        root_folder, "FortniteGame", "Binaries", "Win64", "FortniteClient-Win64-Shipping.exe"
    )
    if os.path.exists(standard):
        return standard

    for dirpath, _, filenames in os.walk(root_folder):
        if "FortniteClient-Win64-Shipping.exe" in filenames:
            return os.path.join(dirpath, "FortniteClient-Win64-Shipping.exe")
    return None

def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r") as f:
                data = json.load(f)
                if "builds" not in data:
                    data["builds"] = {}
                return data
        except Exception:
            pass
    return {"builds": {}}

cfg = load_config()
saved_builds = cfg.get("builds", {})

def save_config():
    data = {
        "username": user_var.get(),
        "selected_build": selected_build_var.get(),
        "builds": saved_builds,
        "redirect_dll": redirect_dll_var.get(),
        "server_dll": server_dll_var.get(),
        "backend_script": backend_var.get(),
        "wine_bin": wine_var.get()
    }
    with open(CONFIG_FILE, "w") as f:
        json.dump(data, f, indent=4)

def refresh_build_dropdown(select_name=None):
    names = list(saved_builds.keys())
    build_dropdown["values"] = names
    if select_name and select_name in saved_builds:
        selected_build_var.set(select_name)
    elif names and selected_build_var.get() not in saved_builds:
        selected_build_var.set(names[0])
    elif not names:
        selected_build_var.set("")

def add_existing_build():
    folder = filedialog.askdirectory(title="Select Extracted Fortnite Build Folder")
    if not folder:
        return
    if not find_fortnite_exe(folder):
        messagebox.showerror("Invalid Build", "Could not find FortniteClient-Win64-Shipping.exe inside that folder!")
        return

    build_name = os.path.basename(os.path.normpath(folder))
    saved_builds[build_name] = folder
    refresh_build_dropdown(build_name)
    save_config()
    status_var.set(f"Added build '{build_name}' ({len(saved_builds)} total build(s) saved).")

def extract_zip_build():
    zip_path = filedialog.askopenfilename(
        title="Select Downloaded Fortnite .ZIP Build",
        filetypes=[("ZIP Archives", "*.zip")]
    )
    if not zip_path:
        return

    dest_dir = filedialog.askdirectory(title="Select Folder to Extract Build Into")
    if not dest_dir:
        return

    build_name = os.path.splitext(os.path.basename(zip_path))[0]
    extract_target = os.path.join(dest_dir, build_name)

    status_var.set(f"Extracting {build_name}... Please wait...")
    extract_btn.config(state="disabled")

    def worker():
        try:
            with zipfile.ZipFile(zip_path, 'r') as zf:
                zf.extractall(extract_target)
            saved_builds[build_name] = extract_target
            refresh_build_dropdown(build_name)
            save_config()
            status_var.set(f"Extracted '{build_name}'! Ready to launch.")
            messagebox.showinfo("Done", f"Extracted and added build '{build_name}'!")
        except Exception as e:
            status_var.set("Extraction failed.")
            messagebox.showerror("Error", f"Failed to extract ZIP:\n{e}")
        finally:
            extract_btn.config(state="normal")

    threading.Thread(target=worker, daemon=True).start()

game_process = None

def close_running_game():
    global game_process
    if game_process and game_process.poll() is None:
        game_process.terminate()
        game_process = None

    if CURRENT_OS == "Windows":
        subprocess.run(
            ["taskkill", "/F", "/IM", "FortniteClient-Win64-Shipping.exe"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
    elif CURRENT_OS == "Darwin":
        subprocess.run(
            ["killall", "-9", "FortniteClient-Win64-Shipping.exe"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )

def switch_chapter_build():
    close_running_game()
    status_var.set("Exited Fortnite to switch Chapter/Build.")

    if len(saved_builds) == 0:
        messagebox.showwarning(
            "No Builds Found",
            "You don't have any Fortnite builds added yet!\n\nClick '+ Add Build Folder' or '+ Extract .ZIP Build' to add your first build."
        )
        return

    if len(saved_builds) == 1:
        only_build = list(saved_builds.keys())[0]
        add_more = messagebox.askyesno(
            "Only 1 Build Installed",
            f"You only have ONE build installed right now ({only_build}).\n\n"
            "To switch Chapters or Seasons, you need to add more builds!\n"
            "Would you like to add another build folder now?"
        )
        if add_more:
            add_existing_build()
        return

    build_names = list(saved_builds.keys())
    current = selected_build_var.get()
    next_index = (build_names.index(current) + 1) % len(build_names) if current in build_names else 0
    next_build = build_names[next_index]
    selected_build_var.set(next_build)
    save_config()
    messagebox.showinfo(
        "Switched Build",
        f"Switched active build to: {next_build}\n\nClick '1. LAUNCH GAME' whenever you're ready to play!"
    )

def start_backend_if_configured():
    backend_path = backend_var.get().strip()
    if backend_path and os.path.exists(backend_path):
        backend_dir = os.path.dirname(backend_path)
        if backend_path.endswith(".bat") or backend_path.endswith(".exe"):
            subprocess.Popen([backend_path], cwd=backend_dir, shell=True)
        elif backend_path.endswith(".js"):
            subprocess.Popen(["node", backend_path], cwd=backend_dir)

def launch_game():
    global game_process
    save_config()

    build_name = selected_build_var.get()
    build_dir = saved_builds.get(build_name, "")
    redirect_dll = redirect_dll_var.get().strip()
    username = user_var.get().strip()

    if not build_dir or not os.path.exists(build_dir):
        messagebox.showerror("Error", "Please add or select a valid Fortnite build first!")
        return

    exe_path = find_fortnite_exe(build_dir)
    if not exe_path:
        messagebox.showerror("Error", "Could not find FortniteClient-Win64-Shipping.exe in that build!")
        return

    if not os.path.exists(redirect_dll):
        messagebox.showerror("Error", "Please select a valid Redirect DLL (e.g., Cobalt.dll / Sinum.dll)!")
        return

    if not username:
        messagebox.showerror("Error", "Please enter a username!")
        return

    start_backend_if_configured()

    launch_args = [
        exe_path,
        "-epicapp=Fortnite",
        "-epicenv=Prod",
        "-epiclocale=en-us",
        "-epicportal",
        "-noeac",
        "-fromfl=be",
        "-fltoken=h1cdhchd10150221h130eB56",
        "-skippatchcheck",
        f"-AUTH_LOGIN={username}@unused.com",
        "-AUTH_PASSWORD=unused",
        "-AUTH_TYPE=epic"
    ]

    try:
        if CURRENT_OS == "Windows":
            game_process = subprocess.Popen(launch_args)
            status_var.set(f"Launching {build_name} & injecting Redirect DLL...")
            time.sleep(3)
            if inject_dll_windows(game_process.pid, redirect_dll):
                status_var.set(f"Playing {build_name} as {username}.")
            else:
                status_var.set("Game started, but Redirect DLL injection failed.")
                messagebox.showwarning("Warning", "Game started, but Redirect DLL failed to inject.")

        elif CURRENT_OS == "Darwin":
            wine_bin = wine_var.get().strip()
            if not wine_bin or not os.path.exists(wine_bin):
                messagebox.showerror("macOS Error", "Please select your Wine or Whisky binary path.")
                return
            game_bin_dir = os.path.dirname(exe_path)
            env = os.environ.copy()
            env["WINEDLLOVERRIDES"] = f"{os.path.splitext(os.path.basename(redirect_dll))[0]}=n,b"
            game_process = subprocess.Popen([wine_bin] + launch_args, env=env, cwd=game_bin_dir)
            status_var.set(f"Launched {build_name} via Wine as {username}.")

    except Exception as e:
        messagebox.showerror("Launch Failed", str(e))

def inject_multiplayer_dll():
    if CURRENT_OS != "Windows":
        messagebox.showinfo("macOS Note", "Runtime DLL injection is only supported on Windows.")
        return

    server_dll = server_dll_var.get().strip()
    if not game_process or game_process.poll() is not None:
        messagebox.showerror("Error", "Fortnite is not currently running!")
        return

    if not os.path.exists(server_dll):
        messagebox.showerror("Error", "Please select a valid Multiplayer/Server DLL (e.g., Reboot.dll)!")
        return

    if inject_dll_windows(game_process.pid, server_dll):
        status_var.set("Multiplayer Server DLL injected! Ready to host/join matches.")
        messagebox.showinfo("Injected", "Multiplayer DLL injected! Press F3 or use console in-game.")
    else:
        messagebox.showerror("Failed", "Could not inject Multiplayer DLL.")

root = tk.Tk()
os_label = "macOS" if CURRENT_OS == "Darwin" else CURRENT_OS
root.title(f"Galaxy Loader ({os_label})")
root.geometry("540x500" if CURRENT_OS == "Darwin" else "540x440")
root.resizable(False, False)

user_var = tk.StringVar(value=cfg.get("username", "Player"))
selected_build_var = tk.StringVar(value=cfg.get("selected_build", ""))
redirect_dll_var = tk.StringVar(value=cfg.get("redirect_dll", ""))
server_dll_var = tk.StringVar(value=cfg.get("server_dll", ""))
backend_var = tk.StringVar(value=cfg.get("backend_script", ""))
wine_var = tk.StringVar(value=cfg.get("wine_bin", "/Applications/Whisky.app/Contents/Resources/wine/bin/wine64"))
status_var = tk.StringVar(value="Ready.")

def add_file_row(label_text, var, filetypes=None):
    tk.Label(root, text=label_text).pack(anchor="w", padx=15, pady=(6, 0))
    frame = tk.Frame(root)
    frame.pack(padx=15, pady=2, fill="x")
    tk.Entry(frame, textvariable=var, width=52).pack(side="left")
    cmd = lambda: var.set(filedialog.askopenfilename(filetypes=filetypes or [("All Files", "*.*")]) or var.get())
    tk.Button(frame, text="Browse", command=cmd).pack(side="right")

tk.Label(root, text="Username:").pack(anchor="w", padx=15, pady=(10, 0))
tk.Entry(root, textvariable=user_var, width=65).pack(padx=15, pady=2)

tk.Label(root, text="Selected Chapter / Build:").pack(anchor="w", padx=15, pady=(8, 0))
build_frame = tk.Frame(root)
build_frame.pack(padx=15, pady=2, fill="x")

build_dropdown = ttk.Combobox(build_frame, textvariable=selected_build_var, state="readonly", width=26)
build_dropdown.pack(side="left")
refresh_build_dropdown()

tk.Button(build_frame, text="+ Add Build Folder", command=add_existing_build).pack(side="left", padx=6)
extract_btn = tk.Button(build_frame, text="+ Extract .ZIP Build", command=extract_zip_build)
extract_btn.pack(side="left")

add_file_row("Redirect DLL (Cobalt.dll / Sinum.dll):", redirect_dll_var, filetypes=[("DLL Files", "*.dll")])
add_file_row("Multiplayer / Game Server DLL (e.g., Reboot.dll):", server_dll_var, filetypes=[("DLL Files", "*.dll")])
add_file_row("Optional Backend Starter (e.g., LawinServer start.bat / index.js):", backend_var)

if CURRENT_OS == "Darwin":
    add_file_row("Wine / Whisky Binary Path (macOS):", wine_var)

btn_frame = tk.Frame(root)
btn_frame.pack(pady=14)

tk.Button(
    btn_frame, text="1. LAUNCH GAME", bg="#2ecc71", fg="white",
    font=("Arial", 9, "bold"), command=launch_game
).pack(side="left", padx=5, ipadx=8, ipady=5)

tk.Button(
    btn_frame, text="2. INJECT MULTIPLAYER", bg="#3498db", fg="white",
    font=("Arial", 9, "bold"), command=inject_multiplayer_dll
).pack(side="left", padx=5, ipadx=8, ipady=5)

tk.Button(
    btn_frame, text="SWITCH CHAPTER / BUILD", bg="#e67e22", fg="white",
    font=("Arial", 9, "bold"), command=switch_chapter_build
).pack(side="left", padx=5, ipadx=8, ipady=5)

tk.Label(root, textvariable=status_var, fg="#333333", font=("Arial", 9, "italic")).pack(pady=(2, 8))

root.mainloop()
