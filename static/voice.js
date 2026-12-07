(() => {
  const mic=document.querySelector("#speak");
  const prompt=document.querySelector("#prompt");
  const status=document.querySelector("#voice-status");
  const language=document.querySelector("#speech-language");
  const Recognition=window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Recognition || !window.isSecureContext) {
    mic.disabled=true;
    language.disabled=true;
    status.textContent="Voice is unavailable here. Type your request or open the HTTPS site in a supported browser.";
    return;
  }
  let current=null;
  function end(rec) {
    if(current!==rec)return;
    current=null;
    mic.querySelector("span").textContent="Speak";
    mic.setAttribute("aria-pressed","false");
    language.disabled=false;
    prompt.readOnly=false;
    document.querySelector("#planbtn").disabled=false;
  }
  mic.onclick=() => {
    if(current){current.stop();return}
    const rec=new Recognition();
    current=rec;
    rec.lang=language.value;
    rec.interimResults=true;
    rec.continuous=false;
    const before=prompt.value.trimEnd();
    let failed=false, finalText="";
    language.disabled=true;
    prompt.readOnly=true;
    document.querySelector("#planbtn").disabled=true;
    mic.setAttribute("aria-pressed","true");
    mic.querySelector("span").textContent="Stop";
    status.textContent="Allow microphone access when prompted.";
    rec.onstart=()=>{status.textContent="Listening…"};
    rec.onresult=e=>{
      const parts=Array.from(e.results);
      finalText=parts.filter(r=>r.isFinal).map(r=>r[0].transcript).join(" ");
      status.textContent=parts.map(r=>r[0].transcript).join(" ");
    };
    rec.onerror=e=>{
      failed=true;
      const messages={"not-allowed":"Microphone access is blocked. Allow it in site settings or open the site in a new tab.","audio-capture":"No microphone is available.","no-speech":"No speech detected. Try again.","network":"The speech service is unavailable. Please type your request."};
      status.textContent=messages[e.error] || "Voice input stopped. You can type instead.";
    };
    rec.onend=()=>{
      if(current!==rec)return;
      if(finalText){
        prompt.value=[before,finalText.trim()].filter(Boolean).join(" ").slice(0,prompt.maxLength);
        status.textContent="Review your words, then choose Build plan.";
      }else if(!failed){status.textContent="No words captured. Try again or type."}
      end(rec);
    };
    try{rec.start()}catch{status.textContent="Could not start the microphone. Please type your request.";end(rec)}
  };
  for(const event of ["pagehide","hashchange"])window.addEventListener(event,()=>{if(current)current.abort()});
})();
