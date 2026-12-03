(function(){"use strict";self.onmessage=()=>{try{self.requestAnimationFrame(()=>self.postMessage("frame"))}catch{self.postMessage("unavailable")}}})();
