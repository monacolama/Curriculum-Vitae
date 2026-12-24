\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{cv}[2026/12/24 Curriculum a colonna singola, italiano e inglese]

% ---------------------------------------------------------------- Opzioni
%   italian | english   lingua delle etichette (predefinita: italian)
\newif\ifcv@en
\DeclareOption{italian}{\cv@enfalse}
\DeclareOption{english}{\cv@entrue}
\DeclareOption*{\PassOptionsToClass{\CurrentOption}{article}}
\ProcessOptions\relax
\LoadClass[10pt,a4paper]{article}

% ---------------------------------------------------------------- Pacchetti
\RequirePackage[T1]{fontenc}
\RequirePackage[utf8]{inputenc}
% Testo copiabile e leggibile dagli ATS
\input{glyphtounicode}
\pdfgentounicode=1
\ifcv@en
  \RequirePackage[english]{babel}
\else
  \RequirePackage[italian]{babel}
\fi
\RequirePackage[lining]{FiraSans}
\renewcommand{\familydefault}{\sfdefault}
\RequirePackage{microtype}
\RequirePackage[hmargin=1.8cm,vmargin=1.5cm]{geometry}
\RequirePackage{xcolor}
\RequirePackage{graphicx}
\RequirePackage{etoolbox}
\RequirePackage{enumitem}
\RequirePackage{titlesec}
\RequirePackage{needspace}
\ifcv@en
  \RequirePackage[hidelinks,pdfpagemode=UseNone,pdflang=en-GB]{hyperref}
\else
  \RequirePackage[hidelinks,pdfpagemode=UseNone,pdflang=it-IT]{hyperref}
\fi

% ---------------------------------------------------------------- Stile
\definecolor{accento}{HTML}{2F4468}   % colore di nome, titoli e filetti
\definecolor{secondario}{HTML}{555555} % colore di date e contatti

\pagestyle{empty}
\setlength{\parindent}{0pt}
\setlength{\parskip}{3pt}
\AtBeginDocument{\raggedright\setlength{\parindent}{0pt}}

\titleformat{\section}{\large\bfseries\color{accento}}{}{0pt}{}[{\titlerule[0.6pt]}]
\titlespacing*{\section}{0pt}{9pt}{4pt}
\setlist[itemize]{label=\textbullet, leftmargin=1.2em, nosep, topsep=1pt, itemsep=1.5pt}

% ---------------------------------------------------------------- Lingua
% \bilingue{testo italiano}{testo inglese}: sceglie in base alla lingua
\newcommand{\bilingue}[2]{\ifcv@en #2\else #1\fi}

% \sezione{titolo}
\newcommand{\sezione}[1]{%
  \par\ifdim\lastskip>0pt \vskip-\lastskip\fi
  \needspace{5\baselineskip}\section*{#1}}

% ---------------------------------------------------------------- Dati personali
% Ogni campo e' facoltativo: se manca, non viene stampato.
\newcommand{\cv@campo}[1]{%
  \csdef{cv@#1}{}%
  \expandafter\newcommand\csname #1\endcsname[1]{\csdef{cv@#1}{##1}}}
\cv@campo{nome}
\cv@campo{ruolo}
\cv@campo{email}
\cv@campo{telefono}
\cv@campo{citta}
\cv@campo{linkedin}
\cv@campo{github}
\cv@campo{sito}
\cv@campo{datanascita}
\cv@campo{nazionalita}
\cv@campo{foto}

\AtBeginDocument{\hypersetup{
  pdftitle={\cv@nome\space - Curriculum Vitae},
  pdfauthor={\cv@nome},
  pdfsubject={\cv@ruolo}}}

% ---------------------------------------------------------------- Intestazione
\newif\ifcv@primo
\newcommand{\cv@inizioriga}{\cv@primotrue}
\newcommand{\cv@separa}{\ifcv@primo\cv@primofalse\else\ \textbar\ \fi}
% \cv@link{campo}{prefisso url}{prefisso mostrato}
\newcommand{\cv@link}[3]{%
  \ifcsempty{cv@#1}{}{%
    \cv@separa
    \mbox{\href{#2\csuse{cv@#1}}{#3\csuse{cv@#1}}}}}
\newcommand{\cv@testo}[2]{%
  \ifcsempty{cv@#1}{}{\cv@separa\mbox{#2\csuse{cv@#1}}}}

\newcommand{\cv@contatti}{%
  {\raggedright\setlength{\parskip}{2pt}%
   {\Huge\bfseries\color{accento}\cv@nome\par}%
   \ifcsempty{cv@ruolo}{}{\vspace{3pt}{\large\cv@ruolo\par}}%
   \vspace{5pt}%
   \color{secondario}%
   \cv@inizioriga
   \cv@link{email}{mailto:}{}%
   \cv@testo{telefono}{}%
   \cv@testo{citta}{}\par
   \cv@inizioriga
   \cv@link{linkedin}{https://www.linkedin.com/in/}{linkedin.com/in/}%
   \cv@link{github}{https://github.com/}{github.com/}%
   \cv@link{sito}{https://}{}\par
   \cv@inizioriga
   \cv@testo{datanascita}{\bilingue{Data di nascita: }{Date of birth: }}%
   \cv@testo{nazionalita}{\bilingue{Nazionalità: }{Nationality: }}\par}}

% Senza foto i contatti occupano tutta la larghezza.
\newcommand{\intestazione}{%
  \ifcsempty{cv@foto}%
    {\cv@contatti}%
    {\begin{minipage}[c]{\dimexpr\linewidth-3.4cm}\cv@contatti\end{minipage}\hfill
     \begin{minipage}[c]{2.8cm}\raggedleft
       \includegraphics[width=2.8cm,height=3.2cm,keepaspectratio]{\cv@foto}\end{minipage}\par}}

% ---------------------------------------------------------------- Contenuti
\newcommand{\cv@data}[1]{{\color{secondario}#1}}
% Le date seguono il testo invece di stare a destra: cosi' gli ATS non le
% separano dalla voce a cui appartengono.
\newcommand{\cv@condata}[2]{#1\ifblank{#2}{}{\ifblank{#1}{}{ \textbar\ }\cv@data{#2}}}

% \begin{voce}{titolo}{ente}{luogo}{date} testo o itemize \end{voce}
% Ente, luogo e date possono restare vuoti: {}
\newenvironment{voce}[4]{%
  \if@nobreak\else\needspace{3\baselineskip}\fi % mai un titolo isolato a fondo pagina
  \textbf{#1}\par\nopagebreak
  \ifblank{#2#3#4}{}{%
    \vspace{-2pt}%
    \ifblank{#2#3}%
      {\cv@data{#4}}%
      {\cv@condata{\textit{#2\ifblank{#2}{}{\ifblank{#3}{}{, }}#3}}{#4}}%
    \par\nopagebreak}%
}{\par\addvspace{6pt}}

% \vocebreve{titolo}{ente}{data}: una riga, per certificazioni, corsi, premi
\newcommand{\vocebreve}[3]{%
  \cv@condata{\textbf{#1}\ifblank{#2}{}{, #2}}{#3}\par}

% \competenza{categoria}{elenco}
\newcommand{\competenza}[2]{\textbf{#1:} #2\par}

% Autorizzazione al trattamento dei dati, richiesta spesso in Italia
\newcommand{\privacy}[1]{\par\vspace{6pt}{\footnotesize\color{secondario}#1\par}}
