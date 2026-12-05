"""5 步可视化向导页面导出。"""

from src.desktop.pages.step1_import import Step1ImportPage
from src.desktop.pages.step2_clean_diag import Step2CleanDiagPage
from src.desktop.pages.step3_analysis import Step3AnalysisPage
from src.desktop.pages.step4_execute import Step4ExecutePage
from src.desktop.pages.step5_export import Step5ExportPage

__all__ = [
    "Step1ImportPage",
    "Step2CleanDiagPage",
    "Step3AnalysisPage",
    "Step4ExecutePage",
    "Step5ExportPage",
]
