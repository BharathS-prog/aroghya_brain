// Client-side helpers for phone camera captures: rotate, auto-crop and blur warning.

function loadImage(file: File): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const image = new Image();
    image.onload = () => {
      URL.revokeObjectURL(url);
      resolve(image);
    };
    image.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error("image-load-failed"));
    };
    image.src = url;
  });
}

function canvasToFile(canvas: HTMLCanvasElement, name: string, type: string): Promise<File> {
  return new Promise((resolve, reject) => {
    canvas.toBlob((blob) => {
      if (!blob) {
        reject(new Error("canvas-encode-failed"));
        return;
      }
      resolve(new File([blob], name, { type: blob.type || type }));
    }, type || "image/jpeg", 0.92);
  });
}

function outputName(file: File): string {
  const base = file.name.replace(/\.[^.]+$/, "") || "photo";
  return `${base}.jpg`;
}

export async function rotateImage(file: File, quarterTurns: number): Promise<File> {
  const image = await loadImage(file);
  const turns = ((quarterTurns % 4) + 4) % 4;
  const swap = turns % 2 === 1;
  const canvas = document.createElement("canvas");
  canvas.width = swap ? image.naturalHeight : image.naturalWidth;
  canvas.height = swap ? image.naturalWidth : image.naturalHeight;
  const context = canvas.getContext("2d");
  if (!context) {
    throw new Error("canvas-unavailable");
  }
  context.translate(canvas.width / 2, canvas.height / 2);
  context.rotate((turns * Math.PI) / 2);
  context.drawImage(image, -image.naturalWidth / 2, -image.naturalHeight / 2);
  return canvasToFile(canvas, outputName(file), "image/jpeg");
}

export async function autoCropImage(file: File): Promise<File> {
  const image = await loadImage(file);
  const scale = Math.min(1, 1600 / Math.max(image.naturalWidth, image.naturalHeight));
  const width = Math.max(1, Math.round(image.naturalWidth * scale));
  const height = Math.max(1, Math.round(image.naturalHeight * scale));
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d");
  if (!context) {
    throw new Error("canvas-unavailable");
  }
  context.drawImage(image, 0, 0, width, height);
  const data = context.getImageData(0, 0, width, height);
  const pixels = data.data;
  let left = width;
  let top = height;
  let right = 0;
  let bottom = 0;
  for (let y = 0; y < height; y += 2) {
    for (let x = 0; x < width; x += 2) {
      const offset = (y * width + x) * 4;
      const gray =
        pixels[offset] * 0.299 + pixels[offset + 1] * 0.587 + pixels[offset + 2] * 0.114;
      if (gray < 225) {
        if (x < left) left = x;
        if (x > right) right = x;
        if (y < top) top = y;
        if (y > bottom) bottom = y;
      }
    }
  }
  const margin = 12;
  const cropWidth = right - left;
  const cropHeight = bottom - top;
  if (cropWidth < width * 0.2 || cropHeight < height * 0.2) {
    return file;
  }
  const cropLeft = Math.max(0, left - margin);
  const cropTop = Math.max(0, top - margin);
  const out = document.createElement("canvas");
  out.width = Math.min(width - cropLeft, cropWidth + margin * 2);
  out.height = Math.min(height - cropTop, cropHeight + margin * 2);
  const outContext = out.getContext("2d");
  if (!outContext) {
    throw new Error("canvas-unavailable");
  }
  outContext.drawImage(canvas, cropLeft, cropTop, out.width, out.height, 0, 0, out.width, out.height);
  return canvasToFile(out, outputName(file), "image/jpeg");
}

// Lower variance means a flatter, blurrier image. Threshold tuned for phone photos.
export async function isImageBlurry(file: File, threshold = 55): Promise<boolean> {
  const image = await loadImage(file);
  const size = 256;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext("2d");
  if (!context) {
    throw new Error("canvas-unavailable");
  }
  context.drawImage(image, 0, 0, size, size);
  const data = context.getImageData(0, 0, size, size).data;
  const gray = new Float32Array(size * size);
  for (let index = 0; index < gray.length; index += 1) {
    const offset = index * 4;
    gray[index] = data[offset] * 0.299 + data[offset + 1] * 0.587 + data[offset + 2] * 0.114;
  }
  let sum = 0;
  let count = 0;
  for (let y = 1; y < size - 1; y += 1) {
    for (let x = 1; x < size - 1; x += 1) {
      const index = y * size + x;
      const lap =
        4 * gray[index] -
        gray[index - 1] -
        gray[index + 1] -
        gray[index - size] -
        gray[index + size];
      sum += lap * lap;
      count += 1;
    }
  }
  return count > 0 && sum / count < threshold;
}

export async function prepareCameraPhoto(
  file: File,
): Promise<{ file: File; blurry: boolean }> {
  if (!file.type.startsWith("image/")) {
    return { file, blurry: false };
  }
  let next = file;
  try {
    next = await autoCropImage(file);
  } catch {
    // Keep the original if this browser cannot read pixels.
  }
  let blurry: boolean;
  try {
    blurry = await isImageBlurry(next);
  } catch {
    blurry = false;
  }
  return { file: next, blurry };
}
