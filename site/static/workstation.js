/* Meridian Health - attendant workstation.
 *
 * The desk, CRT housing, pinned notes and notepad are a Three.js/WebGL scene.
 * The page itself is a normal HTML document projected onto the CRT glass so
 * text stays crisp.  Clicking the screen area interacts with the HTML; the
 * canvas handles the desk objects around it.
 */

import * as THREE from "./three.module.js";

const dataEl = document.getElementById("workstation-data");
const canvas = document.getElementById("workstation-canvas");
const screenEl = document.getElementById("crt-screen");
const bootEl = document.getElementById("ws-boot");
const focusToolbar = document.getElementById("focus-toolbar");
const focusLabel = document.getElementById("focus-label");
const focusCopy = document.getElementById("focus-copy");
const focusClose = document.getElementById("focus-close");

let data = {};
try {
    data = JSON.parse(dataEl ? dataEl.textContent : "{}") || {};
} catch (error) {
    data = {};
}

const DESIGN_W = 1000;
const DESIGN_H = 625;
const SCREEN_W = 3.84;
const SCREEN_H = 2.4;
const SCREEN_CENTER = new THREE.Vector3(0, 0.35, 0.51);

let renderer = null;
let scene = null;
let camera = null;
let focusScene = null;
let focusCamera = null;
let focusMesh = null;
let focusBacking = null;
let focusTexture = null;
let focusMode = null;
let noteGroup = null;
let noteMeshes = [];
let notepadMesh = null;
let clickables = [];
let viewMode = "desk";
let camPos = new THREE.Vector3(0, 0.65, 5.5);
let camLook = new THREE.Vector3(0, -0.1, 0.5);
let pointerX = 0;
let pointerY = 0;
let hovered = null;
let hoveredScale = 1;
let lastFrame = 0;
let focusCache = new Map();

const screenCorners = [
    new THREE.Vector3(-SCREEN_W / 2, SCREEN_H / 2, 0).add(SCREEN_CENTER),
    new THREE.Vector3(SCREEN_W / 2, SCREEN_H / 2, 0).add(SCREEN_CENTER),
    new THREE.Vector3(SCREEN_W / 2, -SCREEN_H / 2, 0).add(SCREEN_CENTER),
    new THREE.Vector3(-SCREEN_W / 2, -SCREEN_H / 2, 0).add(SCREEN_CENTER),
];

const viewTargets = {
    desk: {
        pos: new THREE.Vector3(0, 0.65, 5.5),
        look: new THREE.Vector3(0, -0.1, 0.5),
    },
    monitor: {
        pos: new THREE.Vector3(0, 0.55, 4.2),
        look: new THREE.Vector3(0, 0.35, 0.51),
    },
};

function homographyFromPoints(src, dst) {
    const matrix = [];
    const values = [];

    for (let i = 0; i < 4; i += 1) {
        const x = src[i].x;
        const y = src[i].y;
        const X = dst[i].x;
        const Y = dst[i].y;
        matrix.push([x, y, 1, 0, 0, 0, -x * X, -y * X]);
        values.push(X);
        matrix.push([0, 0, 0, x, y, 1, -x * Y, -y * Y]);
        values.push(Y);
    }

    for (let col = 0; col < 8; col += 1) {
        let pivot = col;
        for (let row = col + 1; row < 8; row += 1) {
            if (Math.abs(matrix[row][col]) > Math.abs(matrix[pivot][col])) {
                pivot = row;
            }
        }
        if (Math.abs(matrix[pivot][col]) < 1e-12) return null;
        [matrix[col], matrix[pivot]] = [matrix[pivot], matrix[col]];
        [values[col], values[pivot]] = [values[pivot], values[col]];

        const divisor = matrix[col][col];
        for (let c = col; c < 8; c += 1) matrix[col][c] /= divisor;
        values[col] /= divisor;

        for (let row = 0; row < 8; row += 1) {
            if (row === col) continue;
            const factor = matrix[row][col];
            if (!factor) continue;
            for (let c = col; c < 8; c += 1) {
                matrix[row][c] -= factor * matrix[col][c];
            }
            values[row] -= factor * values[col];
        }
    }

    return values;
}

function makeCanvas(width, height) {
    const c = document.createElement("canvas");
    c.width = width;
    c.height = height;
    return c;
}

function canvasTexture(canvasEl) {
    const texture = new THREE.CanvasTexture(canvasEl);
    texture.colorSpace = THREE.SRGBColorSpace;
    if (renderer) {
        texture.anisotropy = Math.min(
            8,
            renderer.capabilities.getMaxAnisotropy()
        );
    }
    return texture;
}

function addNoise(ctx, width, height, count, alpha) {
    for (let i = 0; i < count; i += 1) {
        ctx.fillStyle = `rgba(60, 46, 24, ${Math.random() * alpha})`;
        ctx.fillRect(Math.random() * width, Math.random() * height, 2, 2);
    }
}

function makeWallTexture() {
    const c = makeCanvas(512, 512);
    const ctx = c.getContext("2d");
    ctx.fillStyle = "#b8ad91";
    ctx.fillRect(0, 0, 512, 512);
    for (let x = 0; x < 512; x += 32) {
        ctx.fillStyle = (x / 32) % 2 === 0
            ? "rgba(255, 255, 255, .045)"
            : "rgba(90, 76, 44, .07)";
        ctx.fillRect(x, 0, 16, 512);
    }
    addNoise(ctx, 512, 512, 3600, .045);
    const texture = canvasTexture(c);
    texture.wrapS = THREE.RepeatWrapping;
    texture.wrapT = THREE.RepeatWrapping;
    texture.repeat.set(3.5, 2.2);
    return texture;
}

function makeWoodTexture() {
    const c = makeCanvas(512, 512);
    const ctx = c.getContext("2d");
    const gradient = ctx.createLinearGradient(0, 0, 512, 512);
    gradient.addColorStop(0, "#6f4b2e");
    gradient.addColorStop(.5, "#825a38");
    gradient.addColorStop(1, "#5d3d26");
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, 512, 512);
    for (let i = 0; i < 90; i += 1) {
        ctx.strokeStyle = `rgba(38, 21, 10, ${.035 + Math.random() * .075})`;
        ctx.lineWidth = 1 + Math.random() * 2;
        ctx.beginPath();
        const base = Math.random() * 512;
        ctx.moveTo(0, base);
        for (let x = 0; x <= 512; x += 24) {
            ctx.lineTo(x, base + Math.sin((x + i * 31) / 54) * 5);
        }
        ctx.stroke();
    }
    addNoise(ctx, 512, 512, 2600, .05);
    const texture = canvasTexture(c);
    texture.wrapS = THREE.RepeatWrapping;
    texture.wrapT = THREE.RepeatWrapping;
    texture.repeat.set(3, 1.4);
    return texture;
}

function makeShadowTexture() {
    const c = makeCanvas(256, 256);
    const ctx = c.getContext("2d");
    const gradient = ctx.createRadialGradient(128, 128, 10, 128, 128, 128);
    gradient.addColorStop(0, "rgba(0, 0, 0, .62)");
    gradient.addColorStop(.55, "rgba(0, 0, 0, .25)");
    gradient.addColorStop(1, "rgba(0, 0, 0, 0)");
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, 256, 256);
    return canvasTexture(c);
}

function makeKeyboardTexture() {
    const c = makeCanvas(1024, 400);
    const ctx = c.getContext("2d");
    ctx.fillStyle = "#cfc3a4";
    ctx.fillRect(0, 0, 1024, 400);
    ctx.fillStyle = "#b9ac8b";
    ctx.fillRect(0, 0, 1024, 26);

    const labels = [
        ["ESC", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "=", "BACK"],
        ["TAB", "Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P", "[", "]", "\\"],
        ["CAPS", "A", "S", "D", "F", "G", "H", "J", "K", "L", ";", "'", "ENTER"],
        ["SHIFT", "Z", "X", "C", "V", "B", "N", "M", ",", ".", "/", "SHIFT"],
        ["CTRL", "ALT", "SPACE", "ALT", "CTRL"],
    ];

    const margin = 20;
    const gap = 7;
    const rowHeight = 62;
    const colWidth = (1024 - margin * 2) / 14;

    labels.forEach((row, rowIndex) => {
        let x = margin;
        const y = 38 + rowIndex * (rowHeight + gap);
        row.forEach((label) => {
            const width = label === "SPACE"
                ? colWidth * 5
                : (label === "SHIFT" ? colWidth * 2.1 : colWidth);
            ctx.fillStyle = "#e6dcc2";
            ctx.fillRect(x, y, width - gap, rowHeight);
            ctx.strokeStyle = "#8d7c53";
            ctx.lineWidth = 2;
            ctx.strokeRect(x, y, width - gap, rowHeight);
            ctx.fillStyle = "#4b4433";
            ctx.font = "bold 18px 'Courier New', monospace";
            ctx.textAlign = "center";
            ctx.textBaseline = "middle";
            ctx.fillText(
                label,
                x + (width - gap) / 2,
                y + rowHeight / 2
            );
            x += width;
        });
    });

    return canvasTexture(c);
}

function makeBrandTexture() {
    const c = makeCanvas(1024, 256);
    const ctx = c.getContext("2d");
    ctx.fillStyle = "#d9cfb2";
    ctx.fillRect(0, 0, 1024, 256);
    ctx.fillStyle = "#2b2a24";
    ctx.font = "bold 78px 'Courier New', monospace";
    ctx.textAlign = "center";
    ctx.fillText("MERIDIAN 286", 512, 108);
    ctx.fillStyle = "#5c5442";
    ctx.font = "bold 27px 'Courier New', monospace";
    ctx.fillText("CLINICAL TELEPROCESSING TERMINAL", 512, 158);
    ctx.fillStyle = "#8a2f1d";
    ctx.fillRect(270, 184, 484, 7);
    ctx.fillStyle = "#8a2f1d";
    ctx.font = "bold 18px 'Courier New', monospace";
    ctx.fillText("PROPERTY OF MERIDIAN HEALTH", 512, 222);
    return canvasTexture(c);
}

function makeCertificateTexture() {
    const c = makeCanvas(900, 600);
    const ctx = c.getContext("2d");
    ctx.fillStyle = "#f4ecd6";
    ctx.fillRect(0, 0, 900, 600);
    ctx.strokeStyle = "#8a2f1d";
    ctx.lineWidth = 8;
    ctx.strokeRect(28, 28, 844, 544);
    ctx.strokeStyle = "#d4a72c";
    ctx.lineWidth = 2;
    ctx.strokeRect(44, 44, 812, 512);
    ctx.fillStyle = "#2b2a24";
    ctx.textAlign = "center";
    ctx.font = "bold 26px 'Courier New', monospace";
    ctx.fillText("MERIDIAN HEALTH", 450, 130);
    ctx.fillStyle = "#8a2f1d";
    ctx.font = "bold 58px 'Courier New', monospace";
    ctx.fillText("ATTESTATION LAB", 450, 215);
    ctx.fillStyle = "#4b4433";
    ctx.font = "bold 24px 'Courier New', monospace";
    ctx.fillText("AUTHORIZED PERSONNEL ONLY", 450, 275);
    ctx.fillText("TERMINAL ROOM 576", 450, 315);
    ctx.fillText("CLEANROOM CERTIFIED 1986", 450, 390);
    ctx.strokeStyle = "#8a2f1d";
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.arc(450, 470, 52, 0, Math.PI * 2);
    ctx.stroke();
    ctx.font = "bold 15px 'Courier New', monospace";
    ctx.fillText("MH", 450, 464);
    ctx.fillText("SEAL", 450, 484);
    return canvasTexture(c);
}

function drawHighlightedCode(ctx, line, startX, y, fontSize) {
    const tokenRe = /(#.*$)|("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|\b(from|import|def|return|if|not|in|and|or|True|False|None|for|while|else|elif|class|try|except|pass|is|with|as)\b|\b\d+\b/g;
    let x = startX;
    let last = 0;
    let match;

    ctx.font = `${fontSize}px "Courier New", monospace`;
    ctx.textAlign = "left";
    ctx.textBaseline = "alphabetic";

    while ((match = tokenRe.exec(line)) !== null) {
        if (match.index > last) {
            const plain = line.slice(last, match.index);
            ctx.fillStyle = "#2a251a";
            ctx.fillText(plain, x, y);
            x += ctx.measureText(plain).width;
        }

        const token = match[0];
        if (token.startsWith("#")) {
            ctx.fillStyle = "#6b7f45";
        } else if (token.startsWith("\"") || token.startsWith("'")) {
            ctx.fillStyle = "#8a2f1d";
        } else if (/^\d+$/.test(token)) {
            ctx.fillStyle = "#1d5b6b";
        } else {
            ctx.fillStyle = "#2f4d8a";
        }

        ctx.fillText(token, x, y);
        x += ctx.measureText(token).width;
        last = match.index + token.length;
    }

    if (last < line.length) {
        ctx.fillStyle = "#2a251a";
        ctx.fillText(line.slice(last), x, y);
    }
}

function makeNotepadTexture(title, code) {
    const width = 1600;
    const height = 1000;
    const c = makeCanvas(width, height);
    const ctx = c.getContext("2d");

    ctx.fillStyle = "#fff8e4";
    ctx.fillRect(0, 0, width, height);

    ctx.strokeStyle = "rgba(84, 132, 176, .28)";
    ctx.lineWidth = 2;
    for (let y = 178; y < height; y += 48) {
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(width, y);
        ctx.stroke();
    }

    ctx.strokeStyle = "rgba(176, 58, 46, .42)";
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(148, 0);
    ctx.lineTo(148, height);
    ctx.stroke();

    ctx.fillStyle = "#4b4433";
    ctx.font = "bold 32px 'Courier New', monospace";
    ctx.textAlign = "left";
    ctx.fillText("MERIDIAN HEALTH / ATTESTATION LAB", 180, 62);

    ctx.fillStyle = "#8a2f1d";
    ctx.font = "bold 24px 'Courier New', monospace";
    ctx.fillText(`CASE NOTES - ${title}`, 180, 103);

    ctx.save();
    ctx.translate(width - 240, 92);
    ctx.rotate(-0.07);
    ctx.strokeStyle = "rgba(138, 47, 29, .46)";
    ctx.lineWidth = 5;
    ctx.strokeRect(-105, -36, 210, 72);
    ctx.fillStyle = "rgba(138, 47, 29, .52)";
    ctx.font = "bold 24px 'Courier New', monospace";
    ctx.textAlign = "center";
    ctx.fillText("REVIEW COPY", 0, 9);
    ctx.restore();

    const lines = code.replace(/\t/g, "    ").split("\n");
    let fontSize = 28;
    let lineHeight = 40;
    const startY = 178;
    const maxWidth = width - 260;
    const available = height - startY - 40;

    ctx.font = `${fontSize}px "Courier New", monospace`;
    const longest = Math.max(
        1,
        ...lines.map((line) => ctx.measureText(line).width)
    );
    if (longest > maxWidth) {
        fontSize = Math.max(17, fontSize * (maxWidth / longest));
        lineHeight = Math.round(fontSize * 1.45);
    }
    if (lines.length * lineHeight > available) {
        fontSize = Math.max(
            15,
            fontSize * (available / (lines.length * lineHeight))
        );
        lineHeight = Math.round(fontSize * 1.45);
    }

    lines.forEach((line, index) => {
        const y = startY + index * lineHeight;
        ctx.fillStyle = "#9a8f72";
        ctx.font = `${fontSize}px "Courier New", monospace`;
        ctx.textAlign = "right";
        ctx.fillText(String(index + 1).padStart(2, " "), 126, y);
        drawHighlightedCode(ctx, line, 180, y, fontSize);
    });

    ctx.save();
    ctx.beginPath();
    ctx.arc(width - 190, height - 138, 82, 0, Math.PI * 2);
    ctx.strokeStyle = "rgba(112, 72, 34, .15)";
    ctx.lineWidth = 13;
    ctx.stroke();
    ctx.restore();

    ctx.fillStyle = "rgba(112, 72, 34, .12)";
    ctx.fillRect(0, height - 34, width, 34);

    return canvasTexture(c);
}

function makeStickyTexture(note) {
    const width = 800;
    const height = 800;
    const c = makeCanvas(width, height);
    const ctx = c.getContext("2d");

    const gradient = ctx.createLinearGradient(0, 0, width, height);
    gradient.addColorStop(0, "#fbf0a8");
    gradient.addColorStop(.55, "#f2dc6b");
    gradient.addColorStop(1, "#e7c94e");
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, width, height);

    addNoise(ctx, width, height, 3400, .055);

    ctx.save();
    const pin = ctx.createRadialGradient(
        width / 2 - 8,
        30,
        2,
        width / 2,
        42,
        25
    );
    pin.addColorStop(0, "#ff9a9a");
    pin.addColorStop(1, "#9b1c1c");
    ctx.beginPath();
    ctx.arc(width / 2, 42, 23, 0, Math.PI * 2);
    ctx.fillStyle = pin;
    ctx.fill();
    ctx.restore();

    ctx.fillStyle = "#6f4c00";
    ctx.font = "bold 30px 'Courier New', monospace";
    ctx.textAlign = "left";
    ctx.fillText((note.label || "NOTE").toUpperCase(), 52, 128);

    ctx.fillStyle = "rgba(111, 76, 0, .35)";
    ctx.fillRect(52, 144, width - 104, 3);

    const text = note.text || "";
    const words = text.split(/\s+/).filter(Boolean);
    const maxWidth = width - 104;
    let fontSize = 34;
    let lineHeight = 48;
    ctx.font = `${fontSize}px "Courier New", monospace`;

    const lines = [];
    let line = "";
    words.forEach((word) => {
        const test = line ? `${line} ${word}` : word;
        if (ctx.measureText(test).width > maxWidth && line) {
            lines.push(line);
            line = word;
        } else {
            line = test;
        }
    });
    if (line) lines.push(line);

    const available = height - 220;
    if (lines.length * lineHeight > available) {
        fontSize = Math.max(
            19,
            fontSize * (available / (lines.length * lineHeight))
        );
        lineHeight = Math.round(fontSize * 1.4);
        ctx.font = `${fontSize}px "Courier New", monospace`;
    }

    ctx.fillStyle = "#3d2e08";
    lines.forEach((entry, index) => {
        ctx.fillText(entry, 52, 200 + index * lineHeight);
    });

    ctx.fillStyle = "rgba(112, 82, 20, .12)";
    ctx.fillRect(0, height - 28, width, 28);

    return canvasTexture(c);
}

function makeDrawerLabelTexture() {
    const width = 512;
    const height = 128;
    const c = makeCanvas(width, height);
    const ctx = c.getContext("2d");

    ctx.fillStyle = "#c9b98a";
    ctx.fillRect(0, 0, width, height);

    ctx.strokeStyle = "rgba(58, 42, 26, .5)";
    ctx.lineWidth = 6;
    ctx.strokeRect(4, 4, width - 8, height - 8);

    ctx.fillStyle = "#3a2a1a";
    ctx.font = "bold 46px 'Courier New', monospace";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("TOP DRAWER", width / 2, height / 2 + 3);

    return canvasTexture(c);
}

function addShadowPlane(parent, width, height, opacity) {
    const shadow = new THREE.Mesh(
        new THREE.PlaneGeometry(width, height),
        new THREE.MeshBasicMaterial({
            map: makeShadowTexture(),
            transparent: true,
            opacity,
            depthWrite: false,
        })
    );
    shadow.rotation.x = -Math.PI / 2;
    shadow.position.y = -0.012;
    parent.add(shadow);
    return shadow;
}

function buildScene() {
    scene = new THREE.Scene();
    scene.background = new THREE.Color(0x15120d);
    scene.fog = new THREE.Fog(0x15120d, 11, 18);

    camera = new THREE.PerspectiveCamera(40, 1, 0.1, 40);
    camera.position.copy(viewTargets.desk.pos);
    camera.lookAt(viewTargets.desk.look);

    const ambient = new THREE.AmbientLight(0x9a8a6a, 1.05);
    scene.add(ambient);

    const key = new THREE.DirectionalLight(0xffe2b0, 2.5);
    key.position.set(-3.5, 5.5, 4.2);
    key.castShadow = true;
    key.shadow.mapSize.set(1024, 1024);
    key.shadow.camera.left = -6;
    key.shadow.camera.right = 6;
    key.shadow.camera.top = 6;
    key.shadow.camera.bottom = -6;
    scene.add(key);

    const fill = new THREE.PointLight(0x54ff9b, 1.2, 4.5, 2);
    fill.position.set(0, 0.35, 1.35);
    scene.add(fill);

    const wall = new THREE.Mesh(
        new THREE.PlaneGeometry(16, 10),
        new THREE.MeshStandardMaterial({
            map: makeWallTexture(),
            roughness: .95,
            metalness: 0,
        })
    );
    wall.position.set(0, 1.45, -2.85);
    scene.add(wall);

    const wainscot = new THREE.Mesh(
        new THREE.BoxGeometry(16, 1.35, 0.16),
        new THREE.MeshStandardMaterial({
            color: 0x394b3b,
            roughness: .9,
        })
    );
    wainscot.position.set(0, -0.95, -2.76);
    scene.add(wainscot);

    const chairRail = new THREE.Mesh(
        new THREE.BoxGeometry(16, 0.1, 0.22),
        new THREE.MeshStandardMaterial({
            color: 0x241f16,
            roughness: .65,
        })
    );
    chairRail.position.set(0, -0.31, -2.68);
    scene.add(chairRail);

    const woodTexture = makeWoodTexture();
    const deskMaterial = new THREE.MeshStandardMaterial({
        map: woodTexture,
        roughness: .7,
        metalness: .02,
    });

    const deskTop = new THREE.Mesh(
        new THREE.BoxGeometry(10.5, 0.3, 4.4),
        deskMaterial
    );
    deskTop.position.set(0, -1.7, 0.95);
    deskTop.castShadow = true;
    deskTop.receiveShadow = true;
    scene.add(deskTop);

    const deskFront = new THREE.Mesh(
        new THREE.BoxGeometry(10.5, 1.6, 0.3),
        new THREE.MeshStandardMaterial({
            color: 0x593b24,
            roughness: .9,
        })
    );
    deskFront.position.set(0, -2.55, 3.0);
    scene.add(deskFront);

    // A small card-file drawer sitting on the desk. Only stage 2 has a printout
    // in it: the captured quote from the previous shift is found here, not on
    // the terminal screen.
    if (data.capturedQuote) {
        const drawer = new THREE.Group();
        drawer.position.set(-0.55, -1.19, 1.55);
        scene.add(drawer);

        const cabinet = new THREE.Mesh(
            new THREE.BoxGeometry(1.35, 0.72, 0.9),
            new THREE.MeshStandardMaterial({
                color: 0x593b24,
                roughness: .82,
            })
        );
        cabinet.castShadow = true;
        cabinet.receiveShadow = true;
        drawer.add(cabinet);

        const drawerFace = new THREE.Mesh(
            new THREE.BoxGeometry(1.18, 0.3, 0.06),
            new THREE.MeshStandardMaterial({
                color: 0x6f4c2f,
                roughness: .7,
            })
        );
        drawerFace.position.set(0, 0.15, 0.46);
        drawerFace.castShadow = true;
        drawerFace.userData.action = "drawer";
        drawer.add(drawerFace);
        clickables.push(drawerFace);

        const drawerLabel = new THREE.Mesh(
            new THREE.PlaneGeometry(0.75, 0.17),
            new THREE.MeshStandardMaterial({
                map: makeDrawerLabelTexture(),
                roughness: .7,
            })
        );
        drawerLabel.position.set(0, 0.2, 0.495);
        drawerLabel.userData.action = "drawer";
        drawer.add(drawerLabel);
        clickables.push(drawerLabel);

        const pull = new THREE.Mesh(
            new THREE.BoxGeometry(0.34, 0.055, 0.07),
            new THREE.MeshStandardMaterial({
                color: 0xb9a56f,
                roughness: .35,
                metalness: .7,
            })
        );
        pull.position.set(0, 0.06, 0.5);
        pull.userData.action = "drawer";
        drawer.add(pull);
        clickables.push(pull);
    }

    const beige = new THREE.MeshStandardMaterial({
        color: 0xd9cfb2,
        roughness: .6,
        metalness: .04,
    });
    const beigeDark = new THREE.MeshStandardMaterial({
        color: 0xb9ad90,
        roughness: .72,
        metalness: .02,
    });
    const darkPlastic = new THREE.MeshStandardMaterial({
        color: 0x23221d,
        roughness: .55,
        metalness: .12,
    });

    const monitor = new THREE.Group();
    scene.add(monitor);

    addShadowPlane(monitor, 5.4, 3.4, .56).position.set(0, -1.53, 0.4);

    const housing = new THREE.Mesh(
        new THREE.BoxGeometry(4.6, 3.1, 0.8),
        beige
    );
    housing.position.set(0, 0.2, -0.12);
    housing.castShadow = true;
    housing.receiveShadow = true;
    monitor.add(housing);

    const bezelShape = new THREE.Shape();
    bezelShape.moveTo(-2.3, -1.35);
    bezelShape.lineTo(2.3, -1.35);
    bezelShape.lineTo(2.3, 1.75);
    bezelShape.lineTo(-2.3, 1.75);
    bezelShape.closePath();

    const screenHole = new THREE.Path();
    screenHole.moveTo(-1.92, -0.85);
    screenHole.lineTo(1.92, -0.85);
    screenHole.lineTo(1.92, 1.55);
    screenHole.lineTo(-1.92, 1.55);
    screenHole.closePath();
    bezelShape.holes.push(screenHole);

    const bezelGeometry = new THREE.ExtrudeGeometry(bezelShape, {
        depth: 0.22,
        bevelEnabled: false,
    });
    bezelGeometry.translate(0, 0, 0.3);

    const bezel = new THREE.Mesh(bezelGeometry, beige);
    bezel.castShadow = true;
    bezel.receiveShadow = true;
    monitor.add(bezel);

    const screenBacking = new THREE.Mesh(
        new THREE.PlaneGeometry(SCREEN_W, SCREEN_H),
        new THREE.MeshStandardMaterial({
            color: 0x0b2015,
            emissive: 0x123a24,
            emissiveIntensity: .9,
            roughness: .32,
            metalness: .05,
        })
    );
    screenBacking.position.copy(SCREEN_CENTER);
    screenBacking.position.z -= 0.01;
    monitor.add(screenBacking);

    const brand = new THREE.Mesh(
        new THREE.PlaneGeometry(1.7, 0.29),
        new THREE.MeshStandardMaterial({
            map: makeBrandTexture(),
            roughness: .7,
        })
    );
    brand.position.set(0, -1.1, 0.523);
    monitor.add(brand);

    const led = new THREE.Mesh(
        new THREE.BoxGeometry(0.065, 0.065, 0.02),
        new THREE.MeshStandardMaterial({
            color: 0x1a401d,
            emissive: 0x62ff6a,
            emissiveIntensity: 2.2,
            roughness: .3,
        })
    );
    led.position.set(1.86, -1.09, 0.524);
    monitor.add(led);

    for (let i = 0; i < 5; i += 1) {
        const vent = new THREE.Mesh(
            new THREE.BoxGeometry(0.03, 0.34, 0.02),
            darkPlastic
        );
        vent.position.set(2.32, 0.2 + i * 0.1, 0.18);
        monitor.add(vent);
    }

    const neck = new THREE.Mesh(
        new THREE.BoxGeometry(1.1, 0.55, 0.85),
        beigeDark
    );
    neck.position.set(0, -1.24, -0.16);
    neck.castShadow = true;
    monitor.add(neck);

    const base = new THREE.Mesh(
        new THREE.BoxGeometry(2.7, 0.15, 1.25),
        beigeDark
    );
    base.position.set(0, -1.45, 0.05);
    base.castShadow = true;
    monitor.add(base);

    const cableCurve = new THREE.CatmullRomCurve3([
        new THREE.Vector3(0.85, -1.4, -0.42),
        new THREE.Vector3(1.6, -1.58, 0.1),
        new THREE.Vector3(2.15, -1.54, 1.1),
        new THREE.Vector3(2.5, -1.52, 1.65),
    ]);
    const cable = new THREE.Mesh(
        new THREE.TubeGeometry(cableCurve, 26, 0.035, 8, false),
        darkPlastic
    );
    monitor.add(cable);

    monitor.traverse((object) => {
        if (object.isMesh) {
            object.userData.action = "monitor";
            clickables.push(object);
        }
    });

    // Sticky notes pinned to the right edge of the monitor.
    noteGroup = new THREE.Group();
    monitor.add(noteGroup);

    const noteLayout = [
        { x: 2.08, y: 1.33, z: 0.56, rz: -0.09, ry: -0.17 },
        { x: 2.3, y: 0.7, z: 0.56, rz: 0.05, ry: -0.13 },
        { x: 2.48, y: 0.07, z: 0.56, rz: -0.04, ry: -0.1 },
    ];

    (data.stickies || []).forEach((note, index) => {
        const layout = noteLayout[index % noteLayout.length];
        const texture = makeStickyTexture(note);
        const mesh = new THREE.Mesh(
            new THREE.PlaneGeometry(0.5, 0.5),
            new THREE.MeshStandardMaterial({
                map: texture,
                roughness: .75,
                emissive: 0x2a2408,
                emissiveIntensity: .12,
            })
        );
        mesh.position.set(layout.x, layout.y, layout.z);
        mesh.rotation.z = layout.rz;
        mesh.rotation.y = layout.ry;
        mesh.userData.action = "note";
        mesh.userData.noteIndex = index;
        noteGroup.add(mesh);
        noteMeshes.push(mesh);
        clickables.push(mesh);
    });

    noteGroup.visible = !document.getElementById("hint-notes")?.hidden;

    // Notepad in front of the monitor.
    const notepad = new THREE.Group();
    notepad.position.set(0.7, -1.18, 1.25);
    notepad.rotation.x = -0.9;
    notepad.rotation.z = -0.025;
    scene.add(notepad);

    const padShadow = new THREE.Mesh(
        new THREE.PlaneGeometry(1.85, 1.2),
        new THREE.MeshBasicMaterial({
            map: makeShadowTexture(),
            transparent: true,
            opacity: .45,
            depthWrite: false,
        })
    );
    padShadow.position.set(0, 0.02, -0.03);
    notepad.add(padShadow);

    const padBacking = new THREE.Mesh(
        new THREE.BoxGeometry(1.66, 1.06, 0.05),
        new THREE.MeshStandardMaterial({
            color: 0x6b4a2f,
            roughness: .82,
        })
    );
    padBacking.position.z = -0.035;
    padBacking.castShadow = true;
    notepad.add(padBacking);

    notepadMesh = new THREE.Mesh(
        new THREE.PlaneGeometry(1.6, 1.0),
        new THREE.MeshStandardMaterial({
            map: makeNotepadTexture(data.codeTitle || "broker.py", data.code || ""),
            roughness: .9,
        })
    );
    notepadMesh.position.z = 0.005;
    notepadMesh.userData.action = "code";
    notepad.add(notepadMesh);
    clickables.push(notepadMesh);

    const clip = new THREE.Mesh(
        new THREE.BoxGeometry(0.46, 0.06, 0.035),
        new THREE.MeshStandardMaterial({
            color: 0x9b9b93,
            roughness: .35,
            metalness: .7,
        })
    );
    clip.position.set(0, 0.49, 0.04);
    notepad.add(clip);

    const pencil = new THREE.Mesh(
        new THREE.CylinderGeometry(0.025, 0.025, 0.92, 6),
        new THREE.MeshStandardMaterial({
            color: 0xd4a72c,
            roughness: .6,
        })
    );
    pencil.rotation.z = Math.PI / 2;
    pencil.position.set(0.92, -0.72, 0.035);
    notepad.add(pencil);

    const pencilTip = new THREE.Mesh(
        new THREE.ConeGeometry(0.03, 0.13, 6),
        new THREE.MeshStandardMaterial({
            color: 0x3a2a1a,
            roughness: .8,
        })
    );
    pencilTip.rotation.z = -Math.PI / 2;
    pencilTip.position.set(1.42, -0.72, 0.035);
    notepad.add(pencilTip);

    // Keyboard, mouse, mug and floppies.
    const keyboard = new THREE.Group();
    keyboard.position.set(-1.42, -1.46, 1.2);
    keyboard.rotation.y = 0.07;
    scene.add(keyboard);

    const keyboardBase = new THREE.Mesh(
        new THREE.BoxGeometry(2.1, 0.12, 0.82),
        beige
    );
    keyboardBase.castShadow = true;
    keyboardBase.receiveShadow = true;
    keyboard.add(keyboardBase);

    const keyboardTop = new THREE.Mesh(
        new THREE.PlaneGeometry(2.0, 0.76),
        new THREE.MeshStandardMaterial({
            map: makeKeyboardTexture(),
            roughness: .82,
        })
    );
    keyboardTop.rotation.x = -Math.PI / 2;
    keyboardTop.position.y = 0.061;
    keyboard.add(keyboardTop);

    const mouse = new THREE.Mesh(
        new THREE.BoxGeometry(0.28, 0.12, 0.42),
        beige
    );
    mouse.position.set(0.55, -1.48, 1.18);
    mouse.castShadow = true;
    scene.add(mouse);

    const mug = new THREE.Group();
    mug.position.set(-2.25, -1.31, 1.02);
    scene.add(mug);

    const mugBody = new THREE.Mesh(
        new THREE.CylinderGeometry(0.22, 0.2, 0.34, 20),
        new THREE.MeshStandardMaterial({
            color: 0xe4d7b4,
            roughness: .52,
        })
    );
    mugBody.castShadow = true;
    mug.add(mugBody);

    const coffee = new THREE.Mesh(
        new THREE.CircleGeometry(0.19, 20),
        new THREE.MeshBasicMaterial({ color: 0x2a160a })
    );
    coffee.rotation.x = -Math.PI / 2;
    coffee.position.y = 0.171;
    mug.add(coffee);

    const handle = new THREE.Mesh(
        new THREE.TorusGeometry(0.12, 0.035, 8, 20, Math.PI),
        new THREE.MeshStandardMaterial({
            color: 0xe4d7b4,
            roughness: .52,
        })
    );
    handle.position.set(0.22, 0, 0);
    handle.rotation.y = Math.PI / 2;
    mug.add(handle);

    const floppyColors = [0x1b1b1b, 0x1d3d6b, 0x6b2b2b];
    floppyColors.forEach((color, index) => {
        const floppy = new THREE.Mesh(
            new THREE.BoxGeometry(0.58, 0.045, 0.58),
            new THREE.MeshStandardMaterial({
                color,
                roughness: .68,
            })
        );
        floppy.position.set(
            2.05 + index * 0.07,
            -1.5 + index * 0.05,
            1.0 - index * 0.1
        );
        floppy.rotation.y = 0.12 + index * 0.05;
        floppy.castShadow = true;
        scene.add(floppy);

        const label = new THREE.Mesh(
            new THREE.PlaneGeometry(0.3, 0.18),
            new THREE.MeshStandardMaterial({
                color: 0xf4ecd6,
                roughness: .9,
            })
        );
        label.rotation.x = -Math.PI / 2;
        label.rotation.z = floppy.rotation.y;
        label.position.set(
            2.05 + index * 0.07,
            -1.476 + index * 0.05,
            1.0 - index * 0.1
        );
        scene.add(label);
    });

    // Wall clock and framed certificate.
    const clock = new THREE.Group();
    clock.position.set(-3.05, 2.05, -2.72);
    scene.add(clock);

    const clockFace = new THREE.Mesh(
        new THREE.CylinderGeometry(0.44, 0.44, 0.055, 36),
        new THREE.MeshStandardMaterial({
            color: 0xf4ecd6,
            roughness: .55,
        })
    );
    clockFace.rotation.x = Math.PI / 2;
    clock.add(clockFace);

    const clockRim = new THREE.Mesh(
        new THREE.TorusGeometry(0.44, 0.045, 10, 36),
        new THREE.MeshStandardMaterial({
            color: 0x2b2a24,
            roughness: .45,
        })
    );
    clock.add(clockRim);

    for (let i = 0; i < 12; i += 1) {
        const tick = new THREE.Mesh(
            new THREE.BoxGeometry(0.018, 0.07, 0.012),
            new THREE.MeshBasicMaterial({ color: 0x191710 })
        );
        const angle = (i / 12) * Math.PI * 2;
        tick.position.set(
            Math.sin(angle) * 0.36,
            Math.cos(angle) * 0.36,
            0.035
        );
        tick.rotation.z = -angle;
        clock.add(tick);
    }

    const hourHand = new THREE.Mesh(
        new THREE.BoxGeometry(0.025, 0.24, 0.012),
        new THREE.MeshBasicMaterial({ color: 0x191710 })
    );
    hourHand.position.y = 0.1;
    hourHand.position.z = 0.04;
    hourHand.rotation.z = 0.6;
    clock.add(hourHand);

    const minuteHand = new THREE.Mesh(
        new THREE.BoxGeometry(0.018, 0.34, 0.012),
        new THREE.MeshBasicMaterial({ color: 0x191710 })
    );
    minuteHand.position.y = 0.14;
    minuteHand.position.z = 0.04;
    minuteHand.rotation.z = -1.2;
    clock.add(minuteHand);

    const frame = new THREE.Mesh(
        new THREE.BoxGeometry(1.35, 0.92, 0.06),
        new THREE.MeshStandardMaterial({
            color: 0x3a2a1a,
            roughness: .72,
        })
    );
    frame.position.set(3.15, 2.12, -2.73);
    scene.add(frame);

    const certificate = new THREE.Mesh(
        new THREE.PlaneGeometry(1.18, 0.78),
        new THREE.MeshStandardMaterial({
            map: makeCertificateTexture(),
            roughness: .85,
        })
    );
    certificate.position.set(3.15, 2.12, -2.69);
    scene.add(certificate);

    // Focus scene for the notepad / sticky note close-up.
    focusScene = new THREE.Scene();
    focusScene.background = new THREE.Color(0x12100c);
    focusCamera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 10);
    focusCamera.position.z = 2;

    focusBacking = new THREE.Mesh(
        new THREE.PlaneGeometry(1, 1),
        new THREE.MeshBasicMaterial({ color: 0x1b1812 })
    );
    focusScene.add(focusBacking);

    focusMesh = new THREE.Mesh(
        new THREE.PlaneGeometry(1, 1),
        new THREE.MeshBasicMaterial({ color: 0xffffff })
    );
    focusScene.add(focusMesh);
}

function updateScreenRect() {
    if (!camera || !screenEl) return;

    camera.updateMatrixWorld(true);

    const width = window.innerWidth;
    const height = window.innerHeight;
    const projected = screenCorners.map((corner) => {
        const point = corner.clone().project(camera);
        return {
            x: (point.x * 0.5 + 0.5) * width,
            y: (-point.y * 0.5 + 0.5) * height,
        };
    });

    screenEl.style.width = `${DESIGN_W}px`;
    screenEl.style.height = `${DESIGN_H}px`;

    // Map the 1000x625 design rectangle onto the four projected corners of
    // the CRT glass.  matrix3d keeps the HTML crisp while the camera pitches.
    const source = [
        { x: 0, y: 0 },
        { x: DESIGN_W, y: 0 },
        { x: DESIGN_W, y: DESIGN_H },
        { x: 0, y: DESIGN_H },
    ];
    const h = homographyFromPoints(source, projected);

    if (h) {
        screenEl.style.transform =
            `matrix3d(${h[0]}, ${h[3]}, 0, ${h[6]}, ` +
            `${h[1]}, ${h[4]}, 0, ${h[7]}, ` +
            `0, 0, 1, 0, ${h[2]}, ${h[5]}, 0, 1)`;
        return;
    }

    // Degenerate projection: fall back to a centred axis-aligned rectangle.
    let minX = Infinity;
    let maxX = -Infinity;
    let minY = Infinity;
    let maxY = -Infinity;
    projected.forEach((point) => {
        minX = Math.min(minX, point.x);
        maxX = Math.max(maxX, point.x);
        minY = Math.min(minY, point.y);
        maxY = Math.max(maxY, point.y);
    });

    const rectWidth = maxX - minX;
    const rectHeight = maxY - minY;
    if (rectWidth <= 0 || rectHeight <= 0) return;

    const scale = Math.min(rectWidth / DESIGN_W, rectHeight / DESIGN_H);
    const offsetX = minX + (rectWidth - DESIGN_W * scale) / 2;
    const offsetY = minY + (rectHeight - DESIGN_H * scale) / 2;
    screenEl.style.transform =
        `translate(${offsetX}px, ${offsetY}px) scale(${scale})`;
}

function resizeFocus() {
    if (!focusCamera || !focusMesh) return;

    const width = window.innerWidth;
    const height = window.innerHeight;
    const aspect = width / height;

    focusCamera.left = -aspect;
    focusCamera.right = aspect;
    focusCamera.top = 1;
    focusCamera.bottom = -1;
    focusCamera.updateProjectionMatrix();

    const texture = focusMesh.material.map;
    if (!texture || !texture.image) return;

    const textureAspect = texture.image.width / texture.image.height;
    const maxWidth = 1.84 * aspect;
    const maxHeight = 1.84;
    let planeWidth = Math.min(maxWidth, maxHeight * textureAspect);
    let planeHeight = planeWidth / textureAspect;

    if (planeHeight > maxHeight) {
        planeHeight = maxHeight;
        planeWidth = planeHeight * textureAspect;
    }

    focusMesh.scale.set(planeWidth, planeHeight, 1);
    focusBacking.scale.set(planeWidth * 1.03, planeHeight * 1.03, 1);
    focusBacking.position.z = -0.01;
}

function setFocusTexture(texture) {
    if (focusTexture && focusTexture !== texture) {
        focusTexture.dispose();
    }
    focusTexture = texture;
    focusMesh.material.map = texture;
    focusMesh.material.needsUpdate = true;
    resizeFocus();
}

function openFocus(kind, index) {
    if (!focusScene) return;

    // Small screens use the real page layout, not the 3D focus view.
    if (window.innerWidth <= 760 || window.innerHeight <= 540) {
        if (kind === "code") {
            const fallback = document.getElementById("code-fallback");
            if (fallback) fallback.hidden = false;
        } else if (kind === "drawer") {
            const fallback = document.getElementById("drawer-fallback");
            if (fallback) fallback.hidden = false;
        }
        return;
    }

    if (kind === "code") {
        if (!data.code) return;
        if (!focusCache.has("code")) {
            focusCache.set(
                "code",
                makeNotepadTexture(
                    data.codeTitle || "broker.py",
                    data.code
                )
            );
        }
        setFocusTexture(focusCache.get("code"));
        focusLabel.textContent = data.codeTitle || "BROKER LOGIC";
        focusCopy.textContent = "Copy code";
        focusCopy.hidden = false;
    } else if (kind === "drawer") {
        if (!data.capturedQuote) return;
        if (!focusCache.has("drawer")) {
            focusCache.set(
                "drawer",
                makeNotepadTexture(
                    "TOP DRAWER",
                    JSON.stringify(data.capturedQuote, null, 2)
                )
            );
        }
        setFocusTexture(focusCache.get("drawer"));
        focusLabel.textContent = "TOP DRAWER";
        focusCopy.textContent = "Copy JSON";
        focusCopy.hidden = false;
    } else {
        const note = (data.stickies || [])[index];
        if (!note) return;
        const key = `note-${index}`;
        if (!focusCache.has(key)) {
            focusCache.set(key, makeStickyTexture(note));
        }
        setFocusTexture(focusCache.get(key));
        focusLabel.textContent = (note.label || "NOTE").toUpperCase();
        focusCopy.hidden = true;
    }

    focusMode = kind;
    renderFocusOnce = true;
    focusToolbar.hidden = false;
    screenEl.classList.add("ws-hidden");
    document.body.classList.add("ws-focus");
}

function closeFocus() {
    focusMode = null;
    screenEl.classList.remove("ws-hidden");
    document.body.classList.remove("ws-focus");
    renderFocusOnce = false;
    updateChrome();
}

async function copyDrawerQuote() {
    if (!data.capturedQuote) return;

    try {
        await navigator.clipboard.writeText(
            JSON.stringify(data.capturedQuote, null, 2)
        );
        focusCopy.textContent = "Copied";
    } catch (error) {
        focusCopy.textContent = "Copy failed";
    }

    setTimeout(() => {
        focusCopy.textContent = "Copy JSON";
    }, 1200);
}

let renderFocusOnce = false;

function updateChrome() {
    const zoomed = viewMode === "monitor";

    document.querySelectorAll('[data-ws-action="monitor"]').forEach((button) => {
        button.textContent = zoomed ? "Back to desk" : "Screen";
    });

    if (!focusToolbar || focusMode) return;

    focusToolbar.hidden = !zoomed;
    if (zoomed) {
        focusLabel.textContent = "TERMINAL 576";
        focusCopy.hidden = true;
    }
}

function setView(mode) {
    viewMode = mode === "monitor" ? "monitor" : "desk";
    updateChrome();
}

function toggleMonitor() {
    if (focusMode) {
        closeFocus();
        return;
    }
    setView(viewMode === "monitor" ? "desk" : "monitor");
}

function setNotesVisible(visible) {
    if (!noteGroup) return;
    noteGroup.visible = Boolean(visible);
}

function onPointerMove(event) {
    pointerX = (event.clientX / window.innerWidth) * 2 - 1;
    pointerY = -((event.clientY / window.innerHeight) * 2 - 1);

    if (!camera || !canvas || focusMode) return;

    const rect = canvas.getBoundingClientRect();
    const ndc = new THREE.Vector2(
        ((event.clientX - rect.left) / rect.width) * 2 - 1,
        -((event.clientY - rect.top) / rect.height) * 2 + 1
    );
    const raycaster = new THREE.Raycaster();
    raycaster.setFromCamera(ndc, camera);
    const hits = raycaster.intersectObjects(clickables, false);
    const next = hits.length ? hits[0].object : null;

    if (hovered && hovered !== next) {
        hovered.scale.setScalar(hoveredScale);
        hovered = null;
    }

    if (next && next.userData.action !== "monitor") {
        if (hovered !== next) {
            hovered = next;
            hoveredScale = next.scale.x;
            next.scale.setScalar(hoveredScale * 1.035);
        }
        canvas.style.cursor = "pointer";
    } else if (next) {
        canvas.style.cursor = "pointer";
    } else {
        canvas.style.cursor = "default";
    }
}

function onPointerDown(event) {
    if (!camera || !canvas) return;

    if (focusMode) {
        if (focusMode === "drawer") copyDrawerQuote();
        return;
    }

    const rect = canvas.getBoundingClientRect();
    const ndc = new THREE.Vector2(
        ((event.clientX - rect.left) / rect.width) * 2 - 1,
        -((event.clientY - rect.top) / rect.height) * 2 + 1
    );
    const raycaster = new THREE.Raycaster();
    raycaster.setFromCamera(ndc, camera);
    const hits = raycaster.intersectObjects(clickables, false);
    if (!hits.length) return;

    const object = hits[0].object;
    if (object.userData.action === "note") {
        openFocus("note", object.userData.noteIndex);
    } else if (object.userData.action === "code") {
        openFocus("code");
    } else if (object.userData.action === "drawer") {
        openFocus("drawer");
    } else if (object.userData.action === "monitor") {
        toggleMonitor();
    }
}

function onResize() {
    if (!renderer || !camera) return;

    const compact = window.innerWidth <= 760 || window.innerHeight <= 540;
    document.body.classList.toggle("ws-scene", !compact);
    if (compact && focusMode) closeFocus();

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    renderer.setSize(window.innerWidth, window.innerHeight);

    camera.aspect = window.innerWidth / window.innerHeight;
    camera.updateProjectionMatrix();
    updateScreenRect();

    if (focusMode) resizeFocus();
    renderFocusOnce = true;
}

function animate(time) {
    requestAnimationFrame(animate);

    if (document.hidden) return;

    if (time - lastFrame < 32) return;
    const delta = Math.min(0.05, (time - lastFrame) / 1000 || 0.033);
    lastFrame = time;

    if (focusMode) {
        if (renderFocusOnce) {
            renderer.render(focusScene, focusCamera);
            renderFocusOnce = false;
        }
        return;
    }

    const target = viewTargets[viewMode];
    const goalPos = target.pos.clone();
    goalPos.x += pointerX * 0.04;
    goalPos.y += pointerY * 0.025;
    const ease = 1 - Math.exp(-delta * 6.5);

    camPos.lerp(goalPos, ease);
    camLook.lerp(target.look, ease);

    camera.position.copy(camPos);
    camera.lookAt(camLook);
    updateScreenRect();

    renderer.render(scene, camera);
}

function enableFallback(reason) {
    document.body.classList.remove("ws-scene");
    document.body.classList.add("workstation-fallback");
    if (bootEl) bootEl.remove();
    if (screenEl) {
        screenEl.style.removeProperty("transform");
        screenEl.style.removeProperty("width");
        screenEl.style.removeProperty("height");
    }
    const drawerFallback = document.getElementById("drawer-fallback");
    if (drawerFallback) drawerFallback.hidden = false;
    // Do not install window.meridianWorkstation: the inline fallback handler
    // uses its absence to know that the real scene did not start.
    console.warn("Workstation WebGL unavailable:", reason);
}

function init() {
    if (!canvas) return;
    if (document.body.classList.contains("workstation-fallback")) return;

    if (window.innerWidth <= 760 || window.innerHeight <= 540) {
        enableFallback("viewport too small");
        return;
    }

    try {
        renderer = new THREE.WebGLRenderer({
            canvas,
            antialias: true,
            powerPreference: "high-performance",
        });
    } catch (error) {
        enableFallback(error);
        return;
    }

    if (!renderer) {
        enableFallback("renderer");
        return;
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    renderer.setSize(window.innerWidth, window.innerHeight);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.08;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;

    buildScene();
    document.body.classList.add("ws-scene");

    camera.aspect = window.innerWidth / window.innerHeight;
    camera.updateProjectionMatrix();
    updateScreenRect();

    window.addEventListener("resize", onResize);
    window.addEventListener("pointermove", onPointerMove, { passive: true });
    canvas.addEventListener("pointerdown", onPointerDown);

    document.querySelectorAll("[data-ws-action]").forEach((button) => {
        button.addEventListener("click", () => {
            const action = button.dataset.wsAction;
            if (action === "monitor") toggleMonitor();
            if (action === "code") openFocus("code");
        });
    });

    focusClose.addEventListener("click", () => {
        if (focusMode) {
            closeFocus();
        } else {
            setView("desk");
        }
    });
    focusCopy.addEventListener("click", async () => {
        if (focusMode === "drawer") {
            copyDrawerQuote();
            return;
        }

        try {
            await navigator.clipboard.writeText(data.code || "");
            focusCopy.textContent = "Copied";
            setTimeout(() => {
                focusCopy.textContent = "Copy code";
            }, 1200);
        } catch (error) {
            focusCopy.textContent = "Copy failed";
        }
    });

    window.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
            if (focusMode) {
                closeFocus();
            } else if (viewMode === "monitor") {
                setView("desk");
            }
        }
    });

    updateChrome();

    window.meridianWorkstation = {
        setNotesVisible,
        openFocus,
        closeFocus,
    };

    renderer.render(scene, camera);
    requestAnimationFrame(animate);

    if (bootEl) {
        requestAnimationFrame(() => {
            bootEl.classList.add("done");
            setTimeout(() => bootEl.remove(), 700);
        });
    }
}

init();
