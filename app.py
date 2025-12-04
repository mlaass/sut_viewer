# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "flask",
# ]
# ///

import os
import sqlite3
import base64
import sys
from io import BytesIO
from flask import Flask, render_template, request, send_file, abort, url_for, redirect

app = Flask(__name__)

# CONFIGURATION
# Change this to the root folder where your .sut files are stored
# Defaults to the current directory if not specified
ROOT_FOLDER = os.getcwd()


def get_last_pos(pattern_str, source_bytes):
    """Finds the last occurrence of a byte pattern in a bytes object."""
    pattern = bytearray(pattern_str, "ascii")
    last_pos = -1
    pos = 0

    while True:
        try:
            pos = source_bytes.find(pattern, pos)
        except:
            break

        if pos == -1:
            break
        last_pos = pos
        pos += 1

    return last_pos


def extract_png_bytes(layer_data):
    """
    Extracts the PNG data from the binary layer blob.
    Follows the logic of the original script: finds the *last* PNG header
    and the *last* IEND footer.
    """
    if not layer_data:
        return None

    # Find the start of the PNG (The original script looked for 'PNG')
    # The PNG signature is actually \x89PNG, but we stick to the user's logic
    # of looking for 'PNG' to ensure compatibility with their specific files.
    begin_pos = get_last_pos("PNG", layer_data)

    if begin_pos == -1:
        return None

    # The original script did begin_pos -= 1.
    # 'PNG' is at offset 1 in the standard header (\x89 P N G ...)
    # So searching for PNG finds index 1. Subtracting 1 gives index 0 (\x89).
    begin_pos -= 1

    # Find the end of the PNG (IEND)
    end_pos = get_last_pos("IEND", layer_data)

    if end_pos == -1:
        # If no IEND found, we might just take the rest of the file or fail
        return None

    # IEND is 4 bytes. We need to include it.
    end_pos += 4

    if begin_pos >= end_pos:
        return None

    return layer_data[begin_pos:end_pos]


def get_safe_path(path):
    """
    Security check to prevent Directory Traversal (e.g. ../../etc/passwd)
    """
    # Join the requested path with the root folder
    abs_path = os.path.abspath(os.path.join(ROOT_FOLDER, path))

    # Ensure the absolute path starts with the ROOT_FOLDER path
    if not abs_path.startswith(os.path.abspath(ROOT_FOLDER)):
        return None

    return abs_path


@app.route("/", defaults={"req_path": ""})
@app.route("/browse/", defaults={"req_path": ""})
@app.route("/browse/<path:req_path>")
def browse(req_path):
    abs_path = get_safe_path(req_path)

    if abs_path is None or not os.path.exists(abs_path):
        return abort(404)

    # If it's a file, redirect to the viewer
    if os.path.isfile(abs_path):
        if abs_path.endswith(".sut"):
            return redirect(url_for("view_sut", file_path=req_path))
        else:
            return "Not a .sut file", 400

    # It's a directory, list contents
    files = []
    folders = []

    try:
        with os.scandir(abs_path) as it:
            for entry in it:
                if entry.name.startswith("."):
                    continue

                # Construct relative path for the link
                rel_path = os.path.join(req_path, entry.name)

                if entry.is_dir():
                    folders.append({"name": entry.name, "path": rel_path})
                elif entry.is_file() and entry.name.lower().endswith(".sut"):
                    files.append({"name": entry.name, "path": rel_path})
    except PermissionError:
        return "Permission Denied", 403

    # Sort for niceness
    folders.sort(key=lambda x: x["name"].lower())
    files.sort(key=lambda x: x["name"].lower())

    parent_path = os.path.dirname(req_path) if req_path else None

    return render_template("index.html", folders=folders, files=files, current_path=req_path, parent_path=parent_path)


@app.route("/view/<path:file_path>")
def view_sut(file_path):
    abs_path = get_safe_path(file_path)

    if abs_path is None or not os.path.isfile(abs_path):
        return abort(404)

    images = []

    try:
        # Open in Read-Only mode for safety
        # URI mode requires Python 3.4+ and SQLite 3.7.7+
        db_uri = f"file:{abs_path}?mode=ro"
        con = sqlite3.connect(db_uri, uri=True)
        cur = con.cursor()

        # Query for layer data
        try:
            cur.execute("SELECT _PW_ID, FileData FROM MaterialFile")
            rows = cur.fetchall()

            for row in rows:
                layer_id = row[0]
                blob_data = row[1]

                png_bytes = extract_png_bytes(blob_data)

                if png_bytes:
                    # Convert to base64 for embedding in HTML
                    b64_img = base64.b64encode(png_bytes).decode("utf-8")
                    images.append({"id": layer_id, "data": b64_img, "size": len(png_bytes)})

        except sqlite3.OperationalError:
            return "Error reading SUT file. It might be corrupted or encrypted.", 500
        finally:
            con.close()

    except Exception as e:
        return f"System Error: {str(e)}", 500

    return render_template(
        "view.html", filename=os.path.basename(file_path), images=images, back_link=os.path.dirname(file_path)
    )


if __name__ == "__main__":
    # Check if a path arg was provided
    if len(sys.argv) > 1 and os.path.isdir(sys.argv[1]):
        ROOT_FOLDER = sys.argv[1]
        print(f"Serving brushes from: {ROOT_FOLDER}")

    print("Starting SUT Browser...")
    print("Go to http://127.0.0.1:5000")
    app.run(debug=True, port=5000)
