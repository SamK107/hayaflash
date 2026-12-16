from django.urls import path

from . import views

app_name = "studio"

urlpatterns = [
    path("", views.home, name="home"),
    path("boutiques/", views.pick, name="pick"),
    path("import/", views.upload, name="upload"),
    path("charte/", views.brand, name="brand"),
    path("photo/<int:pk>/", views.photo, name="photo"),
    path("photo/<int:pk>/traiter/", views.process, name="process"),
    path("photo/<int:pk>/supprimer/", views.delete_asset, name="delete_asset"),
    path("creation/<int:pk>/supprimer/", views.delete_creation, name="delete_creation"),
    path("lot/<uuid:token>/", views.batch, name="batch"),
    path("lot/<uuid:token>/liste/", views.batch_list, name="batch_list"),
    path("lot/<uuid:token>/traiter/", views.batch_process, name="batch_process"),
    path("affiche/", views.poster_new, name="poster"),
    path("creation/<int:pk>/", views.creation_detail, name="creation"),
    path("creation/<int:pk>/appliquer/", views.apply_creation, name="apply"),
    path("creation/<int:pk>/valider/", views.review_creation, name="review"),
    path("creation/<int:pk>/retirer/", views.unapply_creation, name="unapply"),
    path("indicateurs/", views.indicators, name="indicators"),
    path("traitement/<int:pk>/", views.job_status, name="job_status"),
    path("fichier/<str:kind>/<int:pk>/", views.file, name="file"),
]
