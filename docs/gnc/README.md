# 6-DoF GNC 명세서 LaTeX 소스 (`docs/gnc/`)

[53_dof6_gnc_design.md](../10_architecture/53_dof6_gnc_design.md)의 출판용 PDF 명세서(`dof6_gnc_spec.tex`)와 TikZ/PGFPlots 그림 원본(`fig1`–`fig7`)을 보관한다.
저장소에는 `.tex` 원본만 추적하며 빌드 산출물(`.pdf`, `.png`)은 `.gitignore`로 제외한다.

## 사전 요구 도구

- `tectonic` (XeTeX 기반 자동 패키지 관리 LaTeX 컴파일러, Windows 기본 글꼴 `Malgun Gothic` 사용)
- `gswin64c` (Ghostscript 64-bit, PDF → 220 DPI PNG 래스터 변환)

## 빌드 명령 (PowerShell, `docs/gnc/` 기준)

```powershell
Set-Location docs/gnc

# 1) 그림 7종 PDF 컴파일 + 220 DPI PNG 렌더링
$figs = @(
  "fig1_law1_cascade_pid",
  "fig2_law2_three_loop",
  "fig3_antiwindup_bumpless",
  "fig4_flight_envelope",
  "fig5_bode_law1",
  "fig6_bode_law2",
  "fig7_gain_schedule"
)
foreach ($f in $figs) {
  tectonic "$f.tex"
  gswin64c -dSAFER -dBATCH -dNOPAUSE -sDEVICE=png16m -r220 `
    -dTextAlphaBits=4 -dGraphicsAlphaBits=4 `
    -sOutputFile="$f.png" "$f.pdf"
}

# 2) 전체 명세서 PDF 컴파일 (생성된 fig1~fig7 PNG 포함)
tectonic dof6_gnc_spec.tex
```
