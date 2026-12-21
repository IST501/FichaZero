// Leitura de QR code (/ler/): câmera ao vivo quando o navegador deixa (HTTPS ou
// localhost); senão, foto tirada pela câmera do aparelho.
(() => {
  const form = document.getElementById("scan-form");
  const codeInput = document.getElementById("scan-code");
  const scanner = document.getElementById("scanner");
  const video = document.getElementById("scan-video");
  const statusElement = document.getElementById("scan-status");
  const cameraButton = document.getElementById("scan-camera");
  const photoInput = document.getElementById("scan-photo");
  const photoStatus = document.getElementById("photo-status");
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d", { willReadFrequently: true });
  const MAX_SIDE = 1280; // fotos grandes: reduz antes de procurar o QR
  const INTERVAL = 150; // ms entre tentativas na câmera ao vivo

  let detector = null;
  let stream = null;
  let busy = false;

  // Leitor nativo do navegador (Chrome no Android, por exemplo), se houver
  async function getDetector() {
    if (!("BarcodeDetector" in window)) return null;
    try {
      const formats = await BarcodeDetector.getSupportedFormats();
      return formats.includes("qr_code") ? new BarcodeDetector({ formats: ["qr_code"] }) : null;
    } catch {
      return null;
    }
  }

  // Procura um QR code na imagem (vídeo, foto); retorna o texto ou ""
  async function decode(source, width, height) {
    if (detector) {
      try {
        const [found] = await detector.detect(source);
        if (found?.rawValue) return found.rawValue;
      } catch {
        // segue para a jsQR
      }
    }
    if (!window.jsQR) return "";
    const scale = Math.min(1, MAX_SIDE / Math.max(width, height));
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    context.drawImage(source, 0, 0, canvas.width, canvas.height);
    const image = context.getImageData(0, 0, canvas.width, canvas.height);
    return window.jsQR(image.data, image.width, image.height, { inversionAttempts: "attemptBoth" })?.data || "";
  }

  function open(text) {
    stopCamera();
    codeInput.value = text.trim();
    statusElement.textContent = "QR code lido. Abrindo…";
    photoStatus.textContent = "QR code lido. Abrindo…";
    form.submit();
  }

  // ---------- câmera ao vivo ----------
  function stopCamera() {
    stream?.getTracks().forEach((track) => track.stop());
    stream = null;
  }

  async function startCamera() {
    cameraButton.hidden = true;
    scanner.hidden = false;
    statusElement.textContent = "Abrindo a câmera…";
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" } }, audio: false,
      });
    } catch {
      scanner.hidden = true;
      cameraButton.hidden = false;
      photoStatus.textContent = "Não foi possível abrir a câmera. Libere o acesso ou use “Tirar foto do QR code”.";
      return;
    }
    video.srcObject = stream;
    await video.play();
    statusElement.textContent = "Procurando QR code…";
    loop();
  }

  async function loop() {
    if (!stream) return;
    if (!busy && video.readyState >= 2) {
      busy = true;
      const text = await decode(video, video.videoWidth, video.videoHeight);
      busy = false;
      if (text) {
        open(text);
        return;
      }
    }
    setTimeout(loop, INTERVAL);
  }

  // ---------- foto ----------
  async function readPhoto() {
    const [file] = photoInput.files;
    if (!file) return;
    photoStatus.textContent = "Procurando QR code na foto…";
    try {
      const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
      const text = await decode(bitmap, bitmap.width, bitmap.height);
      bitmap.close();
      if (text) {
        open(text);
        return;
      }
      photoStatus.textContent = "Não encontrei um QR code na foto. Tente de novo, mais perto e com o QR inteiro.";
    } catch {
      photoStatus.textContent = "Não foi possível abrir a foto. Tente de novo.";
    } finally {
      photoInput.value = "";
    }
  }

  async function init() {
    detector = await getDetector();
    photoInput.addEventListener("change", readPhoto);
    // A câmera ao vivo só funciona em HTTPS (ou localhost)
    if (window.isSecureContext && navigator.mediaDevices?.getUserMedia) {
      cameraButton.hidden = false;
      cameraButton.addEventListener("click", startCamera);
      // Já mostrou um resultado (lista ou erro)? Espera o usuário pedir de novo
      if (!codeInput.value) startCamera();
    }
    window.addEventListener("pagehide", stopCamera);
  }

  init();
})();
