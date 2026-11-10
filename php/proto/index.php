<?php
// Kurage 通話AI分析 (kcallai) — proto.exbridge.jp 上のデモ入口。自宅サーバー :18367 への透過プロキシ。
// UI は相対パスなので /kcallai/ を起点（.htaccess で全パスを index.php に渡す）に PATH_INFO で中継する。
// バックエンド URL は同ディレクトリの kcallai_config.php で定義（リポジトリには含めない）:
//   <?php define('KCALLAI_BACKEND', 'http://あなたのサーバー:18367');
$__cfg = __DIR__ . '/kcallai_config.php';
if (is_file($__cfg)) { require_once $__cfg; }
$BACKEND = defined('KCALLAI_BACKEND') ? KCALLAI_BACKEND : 'http://127.0.0.1:18367';

if (!isset($_SERVER['PATH_INFO']) || $_SERVER['PATH_INFO'] === '') {
    if (substr($_SERVER['REQUEST_URI'], -1) !== '/' && strpos($_SERVER['REQUEST_URI'], '?') === false) {
        header('Location: /kcallai/', true, 302); exit;
    }
}
$path = isset($_SERVER['PATH_INFO']) ? $_SERVER['PATH_INFO'] : '/';
$qs = isset($_SERVER['QUERY_STRING']) && $_SERVER['QUERY_STRING'] !== '' ? '?' . $_SERVER['QUERY_STRING'] : '';

$ch = curl_init($BACKEND . $path . $qs);
$headers = array('X-Forwarded-Proto: https', 'X-Forwarded-Host: proto.exbridge.jp');
if (!empty($_SERVER['HTTP_X_FORWARDED_FOR'])) { $headers[] = 'X-Forwarded-For: ' . $_SERVER['HTTP_X_FORWARDED_FOR']; }
elseif (!empty($_SERVER['REMOTE_ADDR'])) { $headers[] = 'X-Forwarded-For: ' . $_SERVER['REMOTE_ADDR']; }
if (!empty($_SERVER['HTTP_USER_AGENT'])) { $headers[] = 'User-Agent: ' . $_SERVER['HTTP_USER_AGENT']; }
if (!empty($_SERVER['HTTP_COOKIE'])) { $headers[] = 'Cookie: ' . $_SERVER['HTTP_COOKIE']; }
if (!empty($_SERVER['CONTENT_TYPE'])) { $headers[] = 'Content-Type: ' . $_SERVER['CONTENT_TYPE']; }
curl_setopt_array($ch, array(
    CURLOPT_CUSTOMREQUEST => $_SERVER['REQUEST_METHOD'],
    CURLOPT_RETURNTRANSFER => true, CURLOPT_HEADER => true,
    CURLOPT_HTTPHEADER => $headers, CURLOPT_ENCODING => '',
    CURLOPT_TIMEOUT => 60, CURLOPT_FOLLOWLOCATION => false,
));
if ($_SERVER['REQUEST_METHOD'] !== 'GET') {
    curl_setopt($ch, CURLOPT_POSTFIELDS, file_get_contents('php://input'));
}
$res = curl_exec($ch);
if ($res === false) { http_response_code(502); header('Content-Type: text/plain; charset=utf-8');
    echo 'Kurage 通話AI分析のバックエンドに接続できません'; exit; }
$status = curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
$hsize = curl_getinfo($ch, CURLINFO_HEADER_SIZE);
$ctype = (string)curl_getinfo($ch, CURLINFO_CONTENT_TYPE);
curl_close($ch);
http_response_code($status);
foreach (explode("\r\n", substr($res, 0, $hsize)) as $h) {
    if (stripos($h, 'Content-Type:') === 0 || stripos($h, 'Cache-Control:') === 0 || stripos($h, 'Set-Cookie:') === 0 || stripos($h, 'Content-Disposition:') === 0) { header($h, false); }
    if (stripos($h, 'Location:') === 0) { header('Location: ' . trim(substr($h, 9)), true, $status); }
}
$body = substr($res, $hsize);
if (stripos($ctype, 'text/html') !== false) {
    $tag = '<script>(function(){var s=document.createElement("script");s.src="https://kurage.exbridge.jp/simpletrack.php?url="+encodeURIComponent(location.href)+"&ref="+encodeURIComponent(document.referrer);document.head.appendChild(s)})();</script>';
    // 再販パートナー募集の枠（中身は kurage_web/partner-bar.js。kurage.exbridge.jp 以外では何も出さない）
    $tag .= '<script src="https://kurage.exbridge.jp/partner-bar.js" defer></script>';
    $body = str_replace('</head>', $tag . '</head>', $body);
}
/*kdemo-head*/ $body = preg_replace_callback('~<meta name="robots" content="[^"]*noindex[^"]*">~i', function ($m) { return '<!--kdemo-head--><meta name="robots" content="index,follow,max-image-preview:large"><meta name="description" content="営業やコールセンターの通話録音をAIが文字に起こし、話した割合・要点・次の行動をまとめる通話分析システムのデモです。録音を外に出さず、自社のサーバーで動かせます。"><link rel="canonical" href="https://proto.exbridge.jp/kcallai/"><meta property="og:type" content="website"><meta property="og:site_name" content="Kurage 通話AI分析"><meta property="og:title" content="営業電話の通話録音をAIで分析｜Kurage 通話AI分析 デモ"><meta property="og:description" content="営業やコールセンターの通話録音をAIが文字に起こし、話した割合・要点・次の行動をまとめる通話分析システムのデモです。録音を外に出さず、自社のサーバーで動かせます。"><meta property="og:url" content="https://proto.exbridge.jp/kcallai/"><meta property="og:image" content="https://kurage.exbridge.jp/images/kurage_mascot_simple_v2.png"><meta property="og:locale" content="ja_JP"><meta name="twitter:card" content="summary"><script type="application/ld+json">{"@context": "https://schema.org", "@type": "SoftwareApplication", "name": "Kurage 通話AI分析", "applicationCategory": "BusinessApplication", "operatingSystem": "PHP が動くサーバー", "description": "営業やコールセンターの通話録音をAIが文字に起こし、話した割合・要点・次の行動をまとめる通話分析システムのデモです。録音を外に出さず、自社のサーバーで動かせます。", "url": "https://proto.exbridge.jp/kcallai/", "image": "https://kurage.exbridge.jp/images/kurage_mascot_simple_v2.png", "inLanguage": "ja", "publisher": {"@type": "Organization", "name": "株式会社エクスブリッジ", "url": "https://exbridge.jp/"}}</script><!--/kdemo-head-->'; }, $body);
echo $body;
