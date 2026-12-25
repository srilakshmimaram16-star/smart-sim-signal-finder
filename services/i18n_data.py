"""Multilingual server-side FAQ fallback responses (English, Telugu, Hindi)."""

from __future__ import annotations

FAQ_TEXT: dict[str, dict[str, str]] = {
    "en": {
        "greeting": (
            "Hello! I am the Smart SIM Signal Finder assistant (local FAQ mode — no LLM API key configured). "
            "I can explain how to use the app, check your current search/navigation state, share official "
            "operator links for Jio, Airtel, Vi, and BSNL, and suggest common signal troubleshooting steps."
        ),
        "plan_disclaimer": (
            "I cannot verify live recharge prices or validity right now because current verified plan data "
            "is not loaded. Plan prices vary by telecom circle (LSA) and prepaid/postpaid status. "
            "Please tell me your telecom circle and prepaid/postpaid type, and check the official operator page below."
        ),
        "no_coverage": (
            "No verified coverage candidate is currently loaded for your search. I will never invent a destination. "
            "Try increasing the search radius (1 km / 2 km / 5 km), importing verified CSV records, or checking the "
            "official operator coverage portal."
        ),
        "browser_limit": (
            "A web browser cannot directly read your SIM card's live cellular signal or confirm voice service. "
            "GPS and Wi-Fi internet do NOT prove cellular service. For real selected-SIM detection, install the "
            "included Android companion app."
        ),
        "troubleshoot": (
            "Common no-signal steps:\n"
            "1. Toggle Airplane Mode ON for 15 seconds, then OFF.\n"
            "2. Check if the correct SIM slot is enabled in phone Settings.\n"
            "3. Switch Preferred Network Type temporarily (e.g., 5G/4G/3G auto).\n"
            "4. Check if roaming is enabled if you are outside your home circle.\n"
            "5. Move outdoors or away from thick concrete basements/elevators.\n"
            "6. If still no service, verify SIM status with your operator on another phone."
        ),
        "how_to_use": (
            "How to use Smart SIM Signal Finder:\n"
            "1. Select your SIM operator (Jio, Airtel, Vi, or BSNL) and language.\n"
            "2. Tap 'Find Nearby Signal' and allow GPS location.\n"
            "3. Choose a coverage candidate (review its source and date).\n"
            "4. Tap 'Start Navigation' to request a walking route and voice instructions.\n"
            "5. On arrival, check your phone's actual SIM bars — GPS arrival does NOT confirm live signal."
        ),
        "fallback_note": "Note: Reply generated from verified local FAQ because no live LLM API key is active.",
    },
    "te": {
        "greeting": (
            "నమస్కారం! నేను Smart SIM Signal Finder సహాయకుడిని (లోకల్ FAQ మోడ్ — LLM API కీ కాన్ఫిగర్ చేయలేదు). "
            "ఈ యాప్ ఎలా వాడాలి, ప్రస్తుత నావిగేషన్/కవరేజ్ స్థితి, Jio, Airtel, Vi, BSNL అధికారిక లింకులు "
            "మరియు సిగ్నల్ సమస్యల ప్రాథమిక పరిష్కారాలను తెలియజేయగలను."
        ),
        "plan_disclaimer": (
            "ధృవీకరించబడిన తాజా రీఛార్జ్ ధరలు ప్రస్తుతం లోడ్ కాలేదు కాబట్టి ఖచ్చితమైన ధరలు చెప్పలేను. "
            "ప్లాన్లు టెలికాం సర్కిల్ (LSA) మరియు ప్రీపెయిడ్/పోస్ట్‌పెయిడ్ ఆధారంగా మారుతాయి. "
            "దయచేసి మీ సర్కిల్ మరియు ప్లాన్ రకం చెప్పండి, అలాగే క్రింది అధికారిక వెబ్‌సైట్‌ను చూడండి."
        ),
        "no_coverage": (
            "మీ శోధనలో ధృవీకరించిన కవరేజ్ డేటా అందుబాటులో లేదు. నేను ఊహాజనిత స్థలాన్ని సూచించను. "
            "దయచేసి శోధన పరిధిని (1 km / 2 km / 5 km) పెంచండి లేదా ధృవీకరించిన CSV డేటాను దిగుమతి చేయండి."
        ),
        "browser_limit": (
            "వెబ్ బ్రౌజర్ మీ సిమ్ కార్డ్ లైవ్ సిగ్నల్‌ను నేరుగా చదవలేదు. GPS లేదా Wi-Fi ఇంటర్నెట్ "
            "మొబైల్ నెట్‌వర్క్ సేవకు నిదర్శనం కాదు. నిజమైన సిమ్ సిగ్నల్ గుర్తింపుకు Android కంపానియన్ యాప్ ఉపయోగించండి."
        ),
        "troubleshoot": (
            "సిగ్నల్ లేనప్పుడు చేయాల్సిన ప్రాథమిక చర్యలు:\n"
            "1. Airplane Mode 15 సెకన్లు ఆన్ చేసి మళ్ళీ ఆఫ్ చేయండి.\n"
            "2. సరైన SIM స్లాట్ ఆన్‌లో ఉందో లేదో సెట్టింగ్స్‌లో చూడండి.\n"
            "3. నెట్‌వర్క్ రకాన్ని (5G/4G/Auto) మార్చి ప్రయత్నించండి.\n"
            "4. వేరే సర్కిల్‌లో ఉంటే Roaming ఆన్ ఉందో తనిఖీ చేయండి.\n"
            "5. భవనం లోపల లేదా బేస్‌మెంట్ నుండి బయటకు వచ్చి ప్రయత్నించండి."
        ),
        "how_to_use": (
            "యాప్ వాడే విధానం:\n"
            "1. మీ SIM ఆపరేటర్ (Jio, Airtel, Vi, BSNL) మరియు భాష ఎంచుకోండి.\n"
            "2. 'సమీప సిగ్నల్ కనుగొనండి' నొక్కి GPS అనుమతి ఇవ్వండి.\n"
            "3. ఒక కవరేజ్ పాయింట్ ఎంచుకుని దాని సోర్స్ మరియు తేదీని చూడండి.\n"
            "4. 'నావిగేషన్ ప్రారంభించండి' నొక్కి నడక మార్గం పొందండి.\n"
            "5. చేరుకున్న తర్వాత మీ ఫోన్‌లో నిజమైన SIM సిగ్నల్ తనిఖీ చేయండి."
        ),
        "fallback_note": "గమనిక: లైవ్ LLM API కీ లేనందున లోకల్ FAQ ద్వారా సమాధానం ఇవ్వబడింది.",
    },
    "hi": {
        "greeting": (
            "नमस्ते! मैं Smart SIM Signal Finder सहायक हूँ (लोकल FAQ मोड — LLM API कुंजी सेट नहीं है)। "
            "मैं ऐप का उपयोग, वर्तमान कवरेज/नेविगेशन स्थिति, Jio, Airtel, Vi, BSNL के आधिकारिक लिंक "
            "और सामान्य नेटवर्क समस्या के समाधान बता सकता हूँ।"
        ),
        "plan_disclaimer": (
            "सत्यापित लाइव रिचार्ज कीमतें अभी लोड नहीं हैं, इसलिए मैं अनुमानित कीमतें नहीं बताऊँगा। "
            "प्लान टेलीकॉम सर्कल (LSA) और प्रीपेड/पोस्टपेड के अनुसार बदलते हैं। "
            "कृपया अपना सर्कल और प्लान प्रकार बताएं, और नीचे दिए आधिकारिक पोर्टल पर जांचें।"
        ),
        "no_coverage": (
            "आपकी खोज में कोई सत्यापित कवरेज डेटा उपलब्ध नहीं है। मैं कोई नकली स्थान नहीं बताऊँगा। "
            "खोज दायरा (1 km / 2 km / 5 km) बढ़ाएं या सत्यापित CSV डेटा इम्पोर्ट करें।"
        ),
        "browser_limit": (
            "वेब ब्राउज़र आपके SIM कार्ड का लाइव सेलुलर सिग्नल सीधे नहीं पढ़ सकता। "
            "GPS या Wi-Fi इंटरनेट मोबाइल नेटवर्क सेवा का प्रमाण नहीं है। वास्तविक SIM जांच के लिए Android कंपैनियन ऐप उपयोग करें।"
        ),
        "troubleshoot": (
            "सिग्नल न आने पर सामान्य उपाय:\n"
            "1. Airplane Mode 15 सेकंड के लिए ON करके OFF करें।\n"
            "2. सेटिंग्स में जांचें कि सही SIM चालू है।\n"
            "3. Preferred Network Type (5G/4G/Auto) बदलकर देखें।\n"
            "4. अपने सर्कल से बाहर होने पर Roaming जांचें।\n"
            "5. बंद कमरे या बेसमेंट से बाहर खुले स्थान पर आएं।"
        ),
        "how_to_use": (
            "उपयोग कैसे करें:\n"
            "1. अपना SIM ऑपरेटर (Jio, Airtel, Vi, BSNL) और भाषा चुनें।\n"
            "2. 'नज़दीकी सिग्नल खोजें' दबाएं और GPS अनुमति दें।\n"
            "3. कवरेज पॉइंट चुनकर उसका स्रोत और तारीख देखें।\n"
            "4. 'नेविगेशन शुरू करें' दबाएं और दिशा-निर्देश सुनें।\n"
            "5. पहुँचने पर अपने फोन में असली SIM सिग्नल की जांच करें।"
        ),
        "fallback_note": "नोट: लाइव LLM API कुंजी सक्रिय न होने के कारण यह उत्तर लोकल FAQ से दिया गया है।",
    },
}
